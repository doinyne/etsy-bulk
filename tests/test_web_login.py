"""BatchwiseLab on a server: nothing works without the password."""
import http.client
import os
import re
import socket
import stat
import threading
from urllib.parse import urlencode, urlparse

import pytest

import etsy_web
from test_web import web  # noqa: F401  (fixture)

PASSWORD = "correct horse battery"
HOST = "leopardos.example.com"


class Visitor:
    """A browser that keeps its cookie and doesn't follow redirects."""

    def __init__(self, port, token, address="203.0.113.7"):
        self.port, self.token, self.address, self.cookie = port, token, address, ""

    def request(self, method, path, body=None, form=None, host=HOST, token=True):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        headers = {"Host": host, "X-Forwarded-For": self.address}
        if self.cookie:
            headers["Cookie"] = self.cookie
        if token:
            headers["X-Token"] = self.token
        data = None
        if form is not None:
            data = urlencode(form).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif body is not None:
            data = etsy_web.json.dumps(body).encode()
            headers["Content-Type"] = "application/json"
        conn.request(method, path, body=data, headers=headers)
        r = conn.getresponse()
        out = r.status, dict(r.getheaders()), r.read()
        conn.close()
        cookie = out[1].get("Set-Cookie")
        if cookie:
            self.cookie = cookie.split(";")[0]
        return out

    def log_in(self, password=PASSWORD):
        return self.request("POST", "/login", form={"username": "leopardos", "password": password}, token=False)


@pytest.fixture
def hosted(shop, monkeypatch):
    monkeypatch.setattr(etsy_web.time, "sleep", lambda s: None)  # the pause after a wrong password
    app = etsy_web.App(password=etsy_web.hash_password(PASSWORD, rounds=1000), public_host=HOST)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    server, _ = etsy_web.serve(app, port)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True).start()
    yield app, (lambda **kw: Visitor(port, app.token, **kw))
    server.shutdown()
    server.server_close()


def test_strangers_see_the_front_page_then_the_log_on_page(hosted):
    app, visitor = hosted
    v = visitor()
    status, headers, page = v.request("GET", "/", token=False)
    assert status == 200 and b'href="/login"' in page and app.token.encode() not in page
    assert etsy_web.ETSY_NOTICE.encode() in page and b'href="/privacy"' in page and b'href="/terms"' in page
    for picture in re.findall(rb'src="(/home/[a-z]+\.jpg)"', page):  # its pictures are open too
        assert v.request("GET", picture.decode(), token=False)[0] == 200
    status, _, css = v.request("GET", "/fonts/fonts.css", token=False)  # and its fonts, kept on our own server
    assert status == 200 and b"googleapis" not in page
    for font in re.findall(rb'url\("(/fonts/[a-z0-9-]+\.woff2)"\)', css):
        assert v.request("GET", font.decode(), token=False)[0] == 200
    assert len(re.findall(rb"woff2", css)) == 6
    assert v.request("GET", "/os.js", token=False)[0] == 303
    assert v.request("GET", "/index.html", token=False)[0] == 303
    status, _, page = v.request("GET", "/login", token=False)
    assert status == 200 and b"Log on to BatchwiseLab" in page and app.token.encode() not in page


def test_anyone_can_read_the_privacy_policy(hosted):
    app, visitor = hosted
    v = visitor()
    status, headers, page = v.request("GET", "/privacy", token=False)
    assert status == 200 and headers["Content-Type"].startswith("text/html")
    assert b"Privacy Policy" in page and app.token.encode() not in page
    assert b'href="/privacy"' in v.request("GET", "/login", token=False)[2]
    for path in ("/privacy/../index.html", "/privacy/x", "/os.js"):  # and nothing else has opened up
        assert v.request("GET", path, token=False)[0] == 303


def test_the_api_is_closed_without_logging_on_even_with_the_token(hosted):
    app, visitor = hosted
    v = visitor()
    assert v.request("GET", "/api/state")[0] == 401
    assert v.request("POST", "/api/send", body={})[0] == 401
    assert v.request("POST", "/api/quit", body={})[0] == 401


def test_logging_on_opens_everything(hosted):
    app, visitor = hosted
    v = visitor()
    status, headers, _ = v.log_in()
    assert status == 303 and headers["Location"] == "/"
    cookie = headers["Set-Cookie"]
    for part in ("HttpOnly", "Secure", "SameSite=Lax", "Path=/"):
        assert part in cookie
    status, _, page = v.request("GET", "/", token=False)
    assert status == 200 and app.token.encode() in page
    status, _, body = v.request("GET", "/api/state")
    assert status == 200 and etsy_web.json.loads(body)["hosted"] is True


def test_logged_on_still_needs_the_page_token(hosted):
    _, visitor = hosted
    v = visitor()
    v.log_in()
    assert v.request("POST", "/api/send", body={}, token=False)[0] == 403


def test_a_wrong_password_is_refused(hosted):
    _, visitor = hosted
    v = visitor()
    status, headers, page = v.log_in("guess")
    assert status == 401 and b"isn't right" in page and "Set-Cookie" not in headers
    assert v.request("GET", "/api/state")[0] == 401


def test_made_up_cookies_dont_work(hosted):
    _, visitor = hosted
    v = visitor()
    v.cookie = f"{etsy_web.SESSION_COOKIE}=made-up"
    assert v.request("GET", "/api/state")[0] == 401
    v.cookie = "garbage;;=\x00"
    assert v.request("GET", "/api/state")[0] == 401


def test_too_many_wrong_passwords_lock_that_address_out(hosted):
    _, visitor = hosted
    guesser = visitor(address="198.51.100.9")
    for _ in range(etsy_web.MAX_FAILURES):
        assert guesser.log_in("guess")[0] == 401
    status, _, page = guesser.log_in()  # even the right one, for a while
    assert status == 429 and b"Too many" in page and not guesser.cookie
    owner = visitor(address="203.0.113.7")  # someone else isn't locked out
    assert owner.log_in()[0] == 303


def test_log_off_and_shut_down_end_the_session(hosted):
    _, visitor = hosted
    for path in ("/api/logout", "/api/quit"):
        v = visitor()
        v.log_in()
        status, headers, _ = v.request("POST", path, body={})
        assert status == 200 and "Max-Age=0" in headers["Set-Cookie"]
        v.log_in()  # a fresh session works; the old one doesn't
        old = v.cookie
        v.request("POST", path, body={})
        v.cookie = old
        assert v.request("GET", "/api/state")[0] == 401
    assert visitor().log_in()[0] == 303  # Shut Down didn't stop the server


def test_only_the_public_address_and_this_computer_are_answered(hosted):
    _, visitor = hosted
    v = visitor()
    assert v.request("GET", "/login", host="evil.example", token=False)[0] == 403
    assert v.request("POST", "/login", form={"password": PASSWORD}, host="evil.example", token=False)[0] == 403


def test_sessions_expire(hosted):
    app, visitor = hosted
    v = visitor()
    v.log_in()
    for sid in app.sessions:
        app.sessions[sid] = 1  # long ago
    assert v.request("GET", "/api/state")[0] == 401


def app_with_file(path, password=PASSWORD, salt=b"0123456789abcdef"):
    return etsy_web.App(password=etsy_web.hash_password(password, salt=salt, rounds=1000),
                        public_host=HOST, state_file=str(path))


def test_a_restart_keeps_you_logged_on(shop, tmp_path):
    path = tmp_path / "logins.json"
    before = app_with_file(path)
    sid, _ = before.log_in("203.0.113.7", PASSWORD)
    after = app_with_file(path)
    assert after.session_ok(sid)
    assert after.token == before.token  # pages already open keep working
    after.log_out(sid)
    assert not app_with_file(path).session_ok(sid)  # logging off sticks too


def test_changing_the_password_logs_everyone_off(shop, tmp_path):
    path = tmp_path / "logins.json"
    before = app_with_file(path)
    sid, _ = before.log_in("203.0.113.7", PASSWORD)
    after = app_with_file(path, password="a different password")
    assert not after.session_ok(sid) and after.token != before.token


def test_expired_logins_arent_brought_back(shop, tmp_path):
    path = tmp_path / "logins.json"
    app = app_with_file(path)
    sid, _ = app.log_in("203.0.113.7", PASSWORD)
    app.sessions = {k: 1 for k in app.sessions}
    app._save_logins()
    assert not app_with_file(path).session_ok(sid)


def test_the_logins_file_cant_be_used_to_log_on(shop, tmp_path):
    path = tmp_path / "logins.json"
    app = app_with_file(path)
    sid, _ = app.log_in("203.0.113.7", PASSWORD)
    text = path.read_text()
    assert sid not in text
    assert not any(app.session_ok(k) for k in etsy_web.json.loads(text)["sessions"])
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_damaged_logins_file_starts_fresh(shop, tmp_path):
    path = tmp_path / "logins.json"
    for junk in ("", "not json", "[]", "{}", '{"password": 1}'):
        path.write_text(junk)
        app = app_with_file(path)
        assert app.sessions == {} and app.log_in("203.0.113.7", PASSWORD)[0]


def test_password_file_holds_no_password(tmp_path):
    path = tmp_path / "secret" / "password.json"
    etsy_web.save_password(str(path), PASSWORD)
    text = path.read_text()
    assert PASSWORD not in text
    assert etsy_web.password_matches(etsy_web.json.loads(text), PASSWORD)
    assert not etsy_web.password_matches(etsy_web.json.loads(text), PASSWORD + "!")
    if os.name == "posix":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600


def test_a_public_address_needs_a_password(shop):
    with pytest.raises(SystemExit):
        etsy_web.main(["--public-host", HOST, "--no-browser"])


def test_without_a_password_nothing_changes(web):
    # on your own computer there's no log-on page and the state says so
    assert web.get("/api/state")["hosted"] is False
    status, page = web.call("GET", "/login", token=False)  # the front page's Log on button just opens the app
    assert status == 200 and web.token.encode() in page


def test_the_log_on_page_skips_itself_once_logged_on(hosted):
    _, visitor = hosted
    v = visitor()
    v.log_in()
    status, headers, _ = v.request("GET", "/login", token=False)
    assert status == 303 and headers["Location"] == "/"


def test_the_terms_are_public_and_accepted_once_for_each_log_on(hosted, monkeypatch):
    app, visitor = hosted
    v = visitor()
    assert v.request("GET", "/terms", token=False)[0] == 200 and b'href="/terms"' in v.request("GET", "/login", token=False)[2]
    assert v.request("POST", "/api/terms")[0] == 401
    one, two = app.log_in("a", PASSWORD)[0], app.log_in("b", PASSWORD)[0]
    app.accept_terms(app._key(one), {"version": etsy_web.TERMS_VERSION})
    assert app.terms_ok(app._key(one)) and not app.terms_ok(app._key(two))
    with pytest.raises(etsy_web.Problem):
        app.accept_terms(app._key(two), {"version": "2020-01-01"})
    monkeypatch.setattr(etsy_web, "TERMS_VERSION", "2030-01-01")  # new terms: everyone is asked again
    assert not app.terms_ok(app._key(one))
