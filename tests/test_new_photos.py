"""Adding photos to a listing that already exists, and what happens when Etsy won't make it live."""
import os

import pytest

from test_web import downloaded, web  # noqa: F401  (fixtures)


def add_file(shop, name):
    os.makedirs(shop.path("images"), exist_ok=True)
    with open(shop.path("images/" + name), "wb") as f:
        f.write(b"\xff\xd8" + name.encode())
    return "images/" + name


def names(shop, lid):
    return [i["filename"] for i in sorted(shop.fake.images[lid], key=lambda i: i["rank"])]


@pytest.fixture
def draft(shop):
    """A draft with no photos."""
    return next(i for i, l in shop.fake.listings.items() if l["state"] == "draft" and not shop.fake.images[i])


def status(client, lid):
    return next(l for l in client.get("/api/listings")["listings"] if l["listing_id"] == str(lid))


def test_refused_draft_stays_a_draft_and_can_be_fixed_and_sent_again(downloaded, shop, draft):  # noqa: F811
    downloaded.post("/api/edits", {"listings": {str(draft): {"state": "active"}}})
    job = downloaded.run_job("/api/send")
    assert job["result"]["failed"] == 1
    l = status(downloaded, draft)
    assert (l["original_state"], l["changed"]) == ("draft", True)
    assert shop.fake.listings[draft]["state"] == "draft"

    downloaded.post("/api/edits", {"photos": {str(draft): [add_file(shop, "cat.jpg")]}})
    labels = [c["label"] for c in downloaded.get("/api/review")["listings"][0]["changes"]]
    assert sorted(labels) == ["new photos", "state"]
    job = downloaded.run_job("/api/send")
    assert (job["result"]["ok"], job["result"]["failed"]) == (2, 0)
    assert shop.fake.listings[draft]["state"] == "active" and names(shop, draft) == ["cat.jpg"]
    l = status(downloaded, draft)
    assert (l["original_state"], l["changed"], l["new_photos"]) == ("active", False, [])


def test_new_photos_go_after_the_ones_already_there(downloaded, shop):  # noqa: F811
    lid = shop.ids("leopard")
    before = names(shop, lid)
    downloaded.post("/api/edits", {"photos": {str(lid): [add_file(shop, "b.jpg"), add_file(shop, "a.jpg")]}})
    assert downloaded.get("/api/state")["pending_listings"] == 1
    assert names(shop, lid) == before  # nothing is sent until they say so
    downloaded.run_job("/api/send")
    assert names(shop, lid) == before + ["b.jpg", "a.jpg"]
    shop.fake.requests.clear()
    downloaded.run_job("/api/send")
    assert shop.fake.writes == []


def test_a_photo_that_fails_waits_and_the_listing_isnt_made_live(downloaded, shop, draft):  # noqa: F811
    paths = [add_file(shop, "one.jpg"), add_file(shop, "two.jpg")]
    downloaded.post("/api/edits", {"photos": {str(draft): paths}, "listings": {str(draft): {"state": "active"}}})
    real, seen = shop.fake._upload_image, []

    def second_fails(*a, **kw):
        seen.append(1)
        return (400, {"error": "Too blurry"}) if len(seen) == 2 else real(*a, **kw)
    shop.fake._upload_image = second_fails
    job = downloaded.run_job("/api/send")
    assert job["result"]["failed"] == 2
    assert any("two.jpg" in x and "Too blurry" in x for x in job["lines"])
    assert shop.fake.listings[draft]["state"] == "draft"
    assert status(downloaded, draft)["new_photos"] == ["images/two.jpg"]
    downloaded.run_job("/api/send")
    assert names(shop, draft) == ["one.jpg", "two.jpg"]  # the first isn't sent twice
    assert shop.fake.listings[draft]["state"] == "active"


def test_new_photos_can_be_undone(downloaded, shop):  # noqa: F811
    lid, other = str(shop.ids("leopard")), str(shop.ids("fern_no_sizes"))
    downloaded.post("/api/edits", {"photos": {lid: [add_file(shop, "a.jpg")], other: [add_file(shop, "b.jpg")]}})
    downloaded.post("/api/discard", {"listing_id": lid, "field": "photos"})
    assert [g["listing_id"] for g in downloaded.get("/api/review")["listings"]] == [other]
    downloaded.post("/api/discard", {})
    assert downloaded.get("/api/review")["counts"]["changes"] == 0


def test_only_photos_added_here_and_twenty_at_most(downloaded, shop):  # noqa: F811
    lid = str(shop.ids("leopard"))
    for bad in ("config.json", "images/../config.json", "/etc/passwd"):
        downloaded.post("/api/edits", {"photos": {lid: [bad]}}, expect=400)
    downloaded.post("/api/edits", {"photos": {"999": ["images/a.jpg"]}}, expect=400)
    downloaded.post("/api/edits", {"photos": {lid: ["images/a.jpg"] * 21}}, expect=400)
    downloaded.post("/api/edits", {"photos": {lid: [add_file(shop, f"{i}.jpg") for i in range(19)]}})
    job = downloaded.run_job("/api/send")
    assert any("at most 20 photos" in x for x in job["lines"]) and len(shop.fake.images[int(lid)]) == 2


def test_a_lost_photo_is_a_problem_not_a_crash(downloaded, shop):  # noqa: F811
    lid = str(shop.ids("leopard"))
    downloaded.post("/api/edits", {"photos": {lid: ["images/gone.jpg"]}})
    assert "can't be found" in downloaded.get("/api/review")["problems"][0]["message"]


def test_waiting_photos_can_be_seen_only_with_the_token(downloaded, shop):  # noqa: F811
    add_file(shop, "a.jpg")
    assert downloaded.call("GET", "/api/new-photo?name=a.jpg") == (200, b"\xff\xd8a.jpg")
    assert downloaded.call("GET", "/api/new-photo?name=a.jpg", token=False)[0] == 403
    assert downloaded.call("GET", "/api/new-photo?name=..%2Fconfig.json")[0] == 404


def test_command_line_preview_lists_them_and_a_download_keeps_them(shop):
    import etsy_bulk as eb
    shop.run("export")
    eb.save_new_photos({str(shop.ids("leopard")): [add_file(shop, "a.jpg")]})
    assert "new photos: a.jpg" in shop.run("apply").out
    assert len(shop.fake.images[shop.ids("leopard")]) == 2
    shop.run("export")
    assert "new photos: a.jpg" in shop.run("apply").out
    shop.run("export", "--discard")
    assert "Nothing to change" in shop.run("apply").out
