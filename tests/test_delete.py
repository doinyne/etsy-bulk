"""delete: permanently delete listings, only after a typed confirmation."""
import pytest


@pytest.fixture
def shop(shop):
    assert shop.run("export").code == 0
    shop.fake.requests.clear()
    return shop


def to_delete(shop, *ids):
    shop.write_csv("delete_listings.csv", [{"listing_id": str(i), "note": ""} for i in ids],
                   ["listing_id", "note"])


def test_dry_run_lists_titles_and_deletes_nothing(shop):
    to_delete(shop, shop.ids("expired"))
    r = shop.run("delete")
    assert "Badger Woodland Print" in r.out and "This was a dry run" in r.out
    assert shop.fake.writes == []


def test_wrong_confirmation_deletes_nothing(shop):
    to_delete(shop, shop.ids("expired"), shop.ids("inactive"))
    r = shop.run("delete", "--go", typed="DELETE 1")
    assert "Not confirmed. Nothing was deleted." in r.out
    assert shop.fake.writes == []


def test_confirmed_delete(shop):
    a, b = shop.ids("expired"), shop.ids("inactive")
    to_delete(shop, a, b, a)  # duplicates are ignored
    r = shop.run("delete", "--go", typed="DELETE 2")
    assert "Deleted 2, failed 0" in r.out, r
    assert a not in shop.fake.listings and b not in shop.fake.listings
    assert {(row["listing_id"], row["result"]) for row in shop.logs("delete")} == {
        (str(a), "ok"), (str(b), "ok")}


def test_ids_that_arent_numbers_are_skipped(shop):
    to_delete(shop, "abc", shop.ids("expired"))
    r = shop.run("delete")
    assert "'abc' is not a listing id" in r.out and "1 listing(s) will be PERMANENTLY" in r.out


def test_listing_already_gone_is_reported_plainly(shop):
    gone = shop.ids("expired")
    del shop.fake.listings[gone]
    to_delete(shop, gone)
    r = shop.run("delete", "--go", typed="DELETE 1")
    assert "Etsy couldn't find it" in r.out and "Deleted 0, failed 1" in r.out


def test_first_run_without_the_sheet_makes_an_empty_one(shop):
    r = shop.run("delete")
    assert "Made an empty delete_listings.csv" in r.out and "inactive" in r.out


def test_confirmation_can_be_given_up_front(shop):
    """The desktop interface asks for the typed confirmation itself."""
    import argparse
    import etsy_bulk as eb
    lid = shop.ids("expired")
    to_delete(shop, lid)
    with pytest.raises(SystemExit, match="Not confirmed"):
        eb.cmd_delete(argparse.Namespace(go=True, confirmation="DELETE 2"))  # wrong count
    assert lid in shop.fake.listings
    result = eb.cmd_delete(argparse.Namespace(go=True, confirmation="DELETE 1"))
    assert result["deleted"] == 1 and lid not in shop.fake.listings


def test_deleted_listings_leave_the_spreadsheets(shop):
    lid = shop.ids("expired")
    to_delete(shop, lid)
    shop.run("delete", "--go", typed="DELETE 1")
    assert str(lid) not in {r["listing_id"] for r in shop.read_csv("listings.csv")}
    assert str(lid) not in {r["listing_id"] for r in shop.read_csv("variations.csv")}
    assert "Nothing to change" in shop.run("apply").out
