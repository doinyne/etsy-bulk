"""Etsy's 6-hour rule: a fresh copy is fetched in time, without losing edits that haven't been
sent or overwriting newer values on Etsy. And backups don't pile up for ever."""
import json
import os
from datetime import datetime, timedelta

import pytest

import etsy_bulk as eb
from test_web import downloaded, listing, web  # noqa: F401 (fixtures)


def make_older(shop, hours):
    """Pretend the shop was downloaded this long ago."""
    snap = eb.load_snapshot()
    snap["exported_at"] = (datetime.now().astimezone() - timedelta(hours=hours)).isoformat()
    eb.save_snapshot(snap)


def on_etsy(shop, lid, size):
    """(product, offering) for a size in the pretend shop."""
    p = next(p for p in shop.fake.inventories[lid]["products"] if eb.variation_key(p) == size)
    return p, p["offerings"][0]


# --- keeping unsent edits -------------------------------------------------------------------
def test_a_download_keeps_unsent_edits_and_brings_in_etsys_changes(shop):
    lid, other = shop.ids("leopard"), shop.ids("fern_no_sizes")
    shop.run("export")
    shop.edit_listing(lid, title="My new title")
    shop.edit_variation(lid, "Size: A3", price="19.50")
    shop.fake.listings[lid]["description"] = "Changed on Etsy"
    shop.fake.listings[other]["title"] = "Also changed on Etsy"
    on_etsy(shop, lid, "Size: A4")[1]["quantity"] = 7
    r = shop.run("export")
    assert "Kept 2 change(s)" in r.out
    rows = {row["listing_id"]: row for row in shop.read_csv("listings.csv")}
    assert rows[str(lid)]["title"] == "My new title"
    assert rows[str(lid)]["description"] == "Changed on Etsy"
    assert rows[str(other)]["title"] == "Also changed on Etsy"
    lc, ic, problems = eb.plan_changes(eb.load_snapshot())
    assert lc == {str(lid): {"title": "My new title"}}
    assert ic == {str(lid): {"Size: A3": {"price": 19.5}}}
    assert problems == []
    assert shop.run("apply", "--go").code == 0
    assert shop.fake.listings[lid]["title"] == "My new title"
    assert shop.fake.listings[lid]["description"] == "Changed on Etsy"
    assert on_etsy(shop, lid, "Size: A4")[1]["quantity"] == 7


def test_an_edit_etsy_already_has_is_no_longer_waiting(shop):
    lid = shop.ids("leopard")
    shop.run("export")
    shop.edit_listing(lid, title="Same on both")
    shop.fake.listings[lid]["title"] = "Same on both"
    shop.run("export")
    assert "Nothing to change" in shop.run("apply").out


def test_half_finished_edits_are_kept_as_typed(shop):
    lid = shop.ids("leopard")
    shop.run("export")
    shop.edit_variation(lid, "Size: A3", price="about 20")
    shop.run("export")
    assert "price 'about 20' isn't a number" in shop.run("apply").out


@pytest.mark.parametrize("keep", ["mine", "etsy"])
def test_when_both_changed_the_user_chooses(downloaded, shop, keep):  # noqa: F811
    lid = shop.ids("leopard")
    downloaded.post("/api/edits", {"listings": {lid: {"title": "Mine", "tags": ["cat"]}},
                                   "variations": {lid: {"Size: A3": {"price": "21.00"}}}})
    shop.fake.listings[lid]["title"] = "Newer on Etsy"
    on_etsy(shop, lid, "Size: A3")[1]["price"]["amount"] = 2300
    job = downloaded.run_job("/api/refresh")
    assert job["result"]["conflicts"] == 2
    # held back, and still held back after another download, but nothing else is
    for _ in range(2):
        problems = downloaded.get("/api/review")["problems"]
        assert [p["conflict"]["field"] for p in problems] == ["title", "price"]
        assert "Yours: Mine. On Etsy now: Newer on Etsy" in problems[0]["message"]
        assert [c["field"] for c in downloaded.get("/api/review")["listings"][0]["changes"]] == ["tags"]
        downloaded.run_job("/api/refresh")
    downloaded.run_job("/api/send")
    assert downloaded.get("/api/state")["pending_listings"] == 1 and listing(downloaded, lid)["changed"]
    assert shop.fake.listings[lid]["title"] == "Newer on Etsy"
    for p in problems:
        downloaded.post("/api/settle", {**p["conflict"], "keep": keep})
    assert downloaded.get("/api/review")["problems"] == []
    downloaded.post("/api/settle", {**problems[0]["conflict"], "keep": keep}, expect=400)
    downloaded.run_job("/api/send")
    assert shop.fake.listings[lid]["title"] == ("Mine" if keep == "mine" else "Newer on Etsy")
    assert on_etsy(shop, lid, "Size: A3")[1]["price"]["amount"] == (2100 if keep == "mine" else 2300)


def test_editing_again_doesnt_skip_the_choice_but_undo_settles_it(downloaded, shop):  # noqa: F811
    lid = shop.ids("leopard")
    downloaded.post("/api/edits", {"listings": {lid: {"title": "Mine"}}})
    shop.fake.listings[lid]["title"] = "Newer on Etsy"
    downloaded.run_job("/api/refresh")
    downloaded.post("/api/edits", {"listings": {lid: {"title": "Mine, longer"}}})
    assert "Yours: Mine, longer" in downloaded.get("/api/review")["problems"][0]["message"]
    downloaded.post("/api/discard", {"listing_id": lid, "field": "title"})
    downloaded.post("/api/edits", {"listings": {lid: {"title": "A later idea"}}})
    review = downloaded.get("/api/review")
    assert review["problems"] == [] and review["listings"][0]["changes"][0]["new"] == "A later idea"


def test_the_menu_asks_which_to_keep(shop):
    lid = shop.ids("leopard")
    shop.run("export")
    shop.edit_listing(lid, title="Mine")
    shop.fake.listings[lid]["title"] = "Newer on Etsy"
    shop.run("export")
    r = shop.run(typed=["3", "mine", "yes", "0"])
    eb.MENU_MODE = False
    assert "was also changed on Etsy" in r.out
    assert shop.fake.listings[lid]["title"] == "Mine"


def test_edits_to_things_gone_from_etsy_are_reported(shop):
    gone, lid = shop.ids("fern_no_sizes"), shop.ids("leopard")
    shop.run("export")
    shop.edit_listing(gone, title="Too late")
    shop.edit_variation(lid, "Size: A3", sku="NEW")
    del shop.fake.listings[gone]
    inv = shop.fake.inventories[lid]
    inv["products"] = [p for p in inv["products"] if eb.variation_key(p) != "Size: A3"]
    out = shop.run("export").out
    assert f"{gone}: your unsent title (Too late) was removed, because the listing is no longer" in out
    assert f"{lid}: your unsent SKU for Size: A3 (NEW) was removed, because that size" in out


def test_prices_that_wont_download_never_cost_the_user_their_edits(shop):
    lid = shop.ids("leopard")
    shop.run("export")
    shop.edit_variation(lid, "Size: A3", price="19.50")
    before = eb.load_snapshot(), shop.read_csv("variations.csv")
    shop.fake.fail_next("GET", rf"/listings/{lid}/inventory", 404, "Not found")
    r = shop.run("export")
    assert r.code == 1 and "your edits are safe" in r.out
    assert (eb.load_snapshot(), shop.read_csv("variations.csv")) == before


# --- the 6-hour rule --------------------------------------------------------------------------
@pytest.mark.parametrize("hours, due, stale", [(1, False, False), (5.5, True, False), (6.1, True, True)])
def test_listings_over_6_hours_old_arent_shown(downloaded, shop, hours, due, stale):  # noqa: F811
    downloaded.post("/api/edits", {"listings": {shop.ids("leopard"): {"title": "Unsent"}}})
    make_older(shop, hours)
    d, review, state = (downloaded.get("/api/" + p) for p in ("listings", "review", "state"))
    assert (d["due"], d["stale"]) == (state["due"], state["stale"]) == (due, stale)
    assert bool(d["listings"]) == bool(review["listings"]) == (not stale)
    assert review["stale"] == stale and state["pending_listings"] == 1


def test_an_automatic_download_happens_once(downloaded, shop):  # noqa: F811
    make_older(shop, 7)
    downloaded.run_job("/api/refresh", {"auto": True})
    assert listing(downloaded, shop.ids("leopard"))
    shop.fake.requests.clear()
    downloaded.run_job("/api/refresh", {"auto": True})  # another open page noticed too
    assert shop.fake.requests == []


def test_a_copy_is_as_old_as_the_start_of_its_download(shop, monkeypatch):
    before = datetime.now().astimezone()
    real = eb.Etsy.all_listings
    seen = []
    monkeypatch.setattr(eb.Etsy, "all_listings", lambda self: (seen.append(datetime.now().astimezone()), real(self))[1])
    shop.run("export")
    assert before <= datetime.fromisoformat(eb.load_snapshot()["exported_at"]) <= seen[0]


def test_old_snapshots_without_a_time_zone_still_work():
    assert 3500 < eb.snapshot_age({"exported_at": (datetime.now() - timedelta(hours=1)).isoformat()}) < 3700
    assert eb.snapshot_age({}) == float("inf")


# --- backups ------------------------------------------------------------------------------------
def backup(days):
    os.makedirs(eb.BACKUP_DIR, exist_ok=True)
    name = f"export_{datetime.now() - timedelta(days=days):%Y-%m-%d_%H%M%S}.json"
    with open(os.path.join(eb.BACKUP_DIR, name), "w") as f:
        json.dump({}, f)
    return name


def test_a_download_deletes_backups_over_30_days_old(shop):
    old, recent = backup(31), backup(29)
    shop.run("export")
    names = os.listdir(shop.path("backups"))
    assert old not in names and recent in names and "latest_export.json" in names


def test_the_newest_backup_and_other_files_are_always_kept(shop):
    older, newest = backup(90), backup(60)
    for name in ("latest_export.json", "my notes.json", "export_copy.json"):
        open(os.path.join(eb.BACKUP_DIR, name), "w").close()
    assert eb.prune_backups() == 1
    assert older not in os.listdir(eb.BACKUP_DIR)
    assert {newest, "latest_export.json", "my notes.json", "export_copy.json"} <= set(os.listdir(eb.BACKUP_DIR))


def test_the_policy_matches_how_long_backups_are_kept():
    page = open(os.path.join(os.path.dirname(eb.__file__), "web", "privacy.html"), encoding="utf-8").read()
    assert f"{eb.KEEP_BACKUPS_DAYS} days, then deleted automatically" in page
