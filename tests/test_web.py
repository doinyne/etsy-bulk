"""The desktop interface's server: its API, run against the pretend shop."""
import base64
import json
import os
import socket
import threading
import time
import urllib.error
import urllib.request

import pytest

import etsy_web


class Client:
    def __init__(self, url, token):
        self.url, self.token = url, token

    def call(self, method, path, body=None, token=True, host=None):
        req = urllib.request.Request(self.url + path.lstrip("/"), method=method,
                                     data=json.dumps(body).encode() if body is not None else None)
        if token:
            req.add_header("X-Token", self.token)
        if host:
            req.add_header("Host", host)
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                raw = r.read()
                return r.status, (json.loads(raw) if r.headers.get_content_type() == "application/json" else raw)
        except urllib.error.HTTPError as e:
            raw = e.read() or b"{}"
            try:
                return e.code, json.loads(raw)
            except ValueError:
                return e.code, raw

    def get(self, path, **kw):
        status, body = self.call("GET", path, **kw)
        assert status == 200, (status, body)
        return body

    def post(self, path, body=None, expect=200):
        status, out = self.call("POST", path, body or {})
        assert status == expect, (status, out)
        return out

    def wait(self, timeout=20):
        end = time.time() + timeout
        while time.time() < end:
            job = self.get("/api/job")["job"]
            if job["status"] != "running":
                return job
            time.sleep(0.02)
        raise AssertionError("job didn't finish")

    def run_job(self, path, body=None):
        self.post(path, body)
        job = self.wait()
        assert job["status"] == "done", job
        return job


@pytest.fixture
def web(shop):
    app = etsy_web.App()
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server, url = etsy_web.serve(app, port)
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
    thread.start()
    c = Client(url, app.token)
    c.shop, c.app, c.thread = shop, app, thread
    yield c
    server.shutdown()
    server.server_close()


@pytest.fixture
def downloaded(web):
    web.run_job("/api/refresh")
    web.shop.fake.requests.clear()
    return web


def listing(web, lid):
    return next(l for l in web.get("/api/listings")["listings"] if l["listing_id"] == str(lid))


# --- safety ------------------------------------------------------------------------
def test_api_needs_the_page_token(web):
    assert web.call("GET", "/api/state", token=False)[0] == 403
    assert web.call("POST", "/api/send", {}, token=False)[0] == 403


def test_requests_for_other_host_names_are_refused(web):
    assert web.call("GET", "/api/state", host="evil.example:80")[0] == 403


def test_page_carries_the_token(web):
    status, page = web.call("GET", "/", token=False)
    assert status == 200 and web.token.encode() in page


def test_files_outside_the_web_folder_cant_be_read(web):
    status, _ = web.call("GET", "/../etsy_bulk.py", token=False)
    assert status == 404


# --- downloading -------------------------------------------------------------------------
def test_state_before_and_after_download(web):
    st = web.get("/api/state")
    assert st["signed_in"] and st["exported_at"] is None
    job = web.run_job("/api/refresh")
    assert job["done"] == job["total"] == 10
    assert any("10 listings" in line for line in job["lines"])
    st = web.get("/api/state")
    assert st["listing_count"] == 10 and st["shop_name"] == "TheLeopardsPrints"


def test_listings_include_sizes_and_sections(downloaded):
    l = listing(downloaded, downloaded.shop.ids("leopard"))
    assert l["section"] == "Animal Wall Art" and l["state"] == "active"
    assert [v["price"] for v in l["variations"]] == ["12.00", "18.00", "25.00"]
    assert "Botanical Prints" in downloaded.get("/api/listings")["sections"]


def test_download_again_wont_silently_throw_away_edits(downloaded):
    lid = downloaded.shop.ids("leopard")
    downloaded.post("/api/edits", {"listings": {lid: {"title": "Unsent"}}})
    job = downloaded.run_job("/api/refresh")
    assert job["result"]["kept"] == 1 and listing(downloaded, lid)["title"] == "Unsent"
    downloaded.run_job("/api/refresh", {"discard": True})
    assert listing(downloaded, lid)["title"] != "Unsent"


# --- editing and reviewing -----------------------------------------------------------------
def test_edit_review_and_send(downloaded):
    lid = downloaded.shop.ids("leopard")
    downloaded.post("/api/edits", {
        "listings": {lid: {"title": "New title", "tags": ["leopard", "art"]}},
        "variations": {lid: {"Size: A3": {"price": "19.50"}}}})
    assert listing(downloaded, lid)["changed"]
    review = downloaded.get("/api/review")
    assert review["counts"] == {"listings": 1, "changes": 3, "problems": 0}
    changes = {(c["field"], c.get("variation")): (c["old"], c["new"])
               for c in review["listings"][0]["changes"]}
    assert changes[("title", None)][1] == "New title"
    assert changes[("tags", None)][1] == "leopard, art"
    assert changes[("price", "Size: A3")] == ("18.00", "19.50")
    assert downloaded.shop.fake.writes == []  # nothing sent yet

    job = downloaded.run_job("/api/send")
    assert job["result"]["ok"] == 2 and job["result"]["failed"] == 0
    assert downloaded.shop.fake.listings[lid]["title"] == "New title"
    assert downloaded.shop.fake.variation(lid, Size="A3")["price"] == 19.50
    assert downloaded.get("/api/review")["counts"]["changes"] == 0
    assert not listing(downloaded, lid)["changed"]


def test_problems_are_listed_with_their_listing(downloaded):
    lid = downloaded.shop.ids("leopard")
    downloaded.post("/api/edits", {"listings": {lid: {"title": "x" * 141}}})
    review = downloaded.get("/api/review")
    assert review["counts"]["problems"] == 1
    assert review["problems"][0]["listing_id"] == str(lid)
    assert "140" in review["problems"][0]["message"]
    assert "140" in listing(downloaded, lid)["problems"][0]


def test_activation_is_counted_for_the_fee_warning(downloaded):
    lid = downloaded.shop.ids("inactive")
    downloaded.post("/api/edits", {"listings": {lid: {"state": "active"}}})
    assert downloaded.get("/api/review")["activations"] == 1


def test_discard_one_field_one_size_or_everything(downloaded):
    lid = downloaded.shop.ids("leopard")
    downloaded.post("/api/edits", {
        "listings": {lid: {"title": "T", "description": "D"}},
        "variations": {lid: {"Size: A3": {"price": "19"}, "Size: A4": {"price": "13"}}}})
    downloaded.post("/api/discard", {"listing_id": lid, "field": "title"})
    downloaded.post("/api/discard", {"listing_id": lid, "variation": "Size: A3"})
    fields = {(c["field"], c.get("variation")) for c in downloaded.get("/api/review")["listings"][0]["changes"]}
    assert fields == {("description", None), ("price", "Size: A4")}
    downloaded.post("/api/discard", {})
    assert downloaded.get("/api/review")["counts"]["changes"] == 0


def test_edits_to_unknown_things_are_refused(downloaded):
    lid = downloaded.shop.ids("leopard")
    assert "can't be edited" in downloaded.post(
        "/api/edits", {"listings": {lid: {"listing_id": "1"}}}, expect=400)["error"]
    assert "no size" in downloaded.post(
        "/api/edits", {"variations": {lid: {"Size: A9": {"price": "1"}}}}, expect=400)["error"]


# --- creating and deleting ---------------------------------------------------------------
def test_upload_check_and_create_a_draft(downloaded):
    photo = base64.b64encode(b"\xff\xd8" + b"x" * 500).decode()
    path = downloaded.post("/api/upload", {"name": "fox one.jpg", "data": photo})["path"]
    assert path == "images/fox one.jpg"
    item = {"template_listing_id": downloaded.shop.ids("leopard"), "title": "Fox Print",
            "description": "A fox.", "tags": ["fox"], "section": "", "images": [path]}
    bad = dict(item, title="", description="")
    check = downloaded.post("/api/check-new", {"items": [item, bad]})
    assert check["ready"] == 1 and check["problems"][0]["item"] == 1
    assert "Fix them first" in downloaded.post("/api/create", {"items": [item, bad]}, expect=400)["error"]

    job = downloaded.run_job("/api/create", {"items": [item]})
    [made] = job["result"]["created"]
    l = listing(downloaded, made["listing_id"])
    assert l["state"] == "draft" and l["title"] == "Fox Print"


def test_upload_refuses_non_images(downloaded):
    out = downloaded.post("/api/upload", {"name": "notes.exe", "data": "eA=="}, expect=400)
    assert "jpg" in out["error"]


def test_delete_needs_the_typed_confirmation(downloaded):
    lid = downloaded.shop.ids("expired")
    out = downloaded.post("/api/delete", {"ids": [lid], "confirmation": "delete"}, expect=400)
    assert "DELETE 1" in out["error"]
    downloaded.run_job("/api/delete", {"ids": [lid], "confirmation": "DELETE 1"})
    assert lid not in downloaded.shop.fake.listings
    assert str(lid) not in {l["listing_id"] for l in downloaded.get("/api/listings")["listings"]}


def test_history_lists_logs_and_backups(downloaded):
    lid = downloaded.shop.ids("leopard")
    downloaded.post("/api/edits", {"listings": {lid: {"title": "Logged"}}})
    downloaded.run_job("/api/send")
    hist = downloaded.get("/api/history")
    [entry] = [e for e in hist["logs"] if e["kind"] == "apply"]
    assert entry["ok"] == 1
    assert hist["backups"]
    rows = downloaded.get(f"/api/log/{entry['name']}")["rows"]
    assert rows[0]["listing_id"] == str(lid)


def test_failed_job_reports_a_plain_message(web, monkeypatch):
    import etsy_bulk as eb
    monkeypatch.setattr(eb, "cmd_export", lambda args: eb.sys.exit("Etsy is having a nap."))
    web.post("/api/refresh")
    job = web.wait()
    assert job["status"] == "failed" and job["error"] == "Etsy is having a nap."


def test_sign_in_from_the_desktop(web, monkeypatch):
    import os
    import etsy_bulk as eb
    os.remove(web.shop.path("tokens.json"))
    with socket.socket() as s:
        s.bind(("localhost", 0))
        port = s.getsockname()[1]
    cfg = eb.load_config() | {"redirect_uri": f"http://localhost:{port}/oauth/redirect"}
    with open(web.shop.path("config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    web.run_job("/api/signin")
    assert web.get("/api/state")["signed_in"]


def test_keys_are_saved(web):
    import etsy_bulk as eb
    web.post("/api/keys", {"keystring": "abc", "shared_secret": "def"})
    assert eb.load_config()["keystring"] == "abc"
    assert "both" in web.post("/api/keys", {"keystring": "abc"}, expect=400)["error"]


def test_shut_down_stops_the_helper(web):
    assert web.post("/api/quit") == {"ok": True}
    web.thread.join(timeout=5)
    assert not web.thread.is_alive(), "the helper kept running after Shut Down"


def test_many_files_at_once_all_load(web):
    """A browser loads the page's scripts in parallel; none may be refused."""
    import concurrent.futures

    def fetch(_):
        with urllib.request.urlopen(web.url + "os.js", timeout=10) as r:
            return r.status

    with concurrent.futures.ThreadPoolExecutor(40) as pool:
        assert list(pool.map(fetch, range(40))) == [200] * 40


def test_the_terms_are_accepted_once_on_this_computer(web):
    state = web.get("/api/state")
    assert state["terms_accepted"] is False
    web.post("/api/terms", {"version": "something else"}, 400)
    web.post("/api/terms", {"version": state["terms_version"]})
    assert web.get("/api/state")["terms_accepted"] is True


def test_example_trends_are_labelled_and_only_in_the_practice_shop():
    web_folder = os.path.join(os.path.dirname(etsy_web.__file__), "web")
    trends, apps = (open(os.path.join(web_folder, f), encoding="utf-8").read() for f in ("trends.js", "apps.js"))
    assert "Example numbers" in trends and "They're made up" in trends
    assert 'id === "trends" && LOS.state && LOS.state.demo ? LOS.openTrends()' in apps
