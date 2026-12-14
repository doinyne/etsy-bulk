"""export: download the whole shop into spreadsheets, with a backup."""
import json
import os

from conftest import make_shop
from fake_etsy import FakeEtsy
import etsy_bulk as eb


def test_downloads_every_listing_in_every_state(shop):
    r = shop.run("export")
    assert r.code == 0, r
    rows = shop.read_csv("listings.csv")
    assert {row["listing_id"] for row in rows} == {str(i) for i in shop.fake.listings}
    assert {row["state"] for row in rows} == {"active", "draft", "inactive", "expired", "sold_out"}
    assert "10 listings" in r.out


def test_writes_one_variation_row_per_size_with_decimal_prices(shop):
    shop.run("export")
    rows = [r for r in shop.read_csv("variations.csv") if r["listing_id"] == str(shop.ids("leopard"))]
    assert [(r["variation"], r["price"], r["sku"], r["quantity"]) for r in rows] == [
        ("Size: A4", "12.00", "LEO-A4", "10"),
        ("Size: A3", "18.00", "LEO-A3", "10"),
        ("Size: A2", "25.00", "LEO-A2", "10"),
    ]


def test_listing_with_two_options_gets_combined_variation_names(shop):
    shop.run("export")
    rows = [r["variation"] for r in shop.read_csv("variations.csv")
            if r["listing_id"] == str(shop.ids("framed"))]
    assert rows == ["Size: A4 | Frame: Unframed", "Size: A4 | Frame: Black",
                    "Size: A3 | Frame: Unframed", "Size: A3 | Frame: Black"]


def test_listing_without_sizes_gets_one_row(shop):
    shop.run("export")
    rows = [r for r in shop.read_csv("variations.csv") if r["listing_id"] == str(shop.ids("fern_no_sizes"))]
    assert len(rows) == 1 and rows[0]["variation"] == "" and rows[0]["price"] == "9.50"


def test_shows_section_names_and_tags_as_text(shop):
    shop.run("export")
    row = next(r for r in shop.read_csv("listings.csv") if r["listing_id"] == str(shop.ids("leopard")))
    assert row["section"] == "Animal Wall Art"
    assert row["tags"] == "leopard print, woodblock print, japandi art"


def test_keeps_accents_emoji_and_line_breaks(shop):
    shop.run("export")
    lid = shop.ids("unicode")
    row = next(r for r in shop.read_csv("listings.csv") if r["listing_id"] == str(lid))
    assert row["title"] == "Café Leopard – Art Déco Print 🐆"
    assert row["description"] == shop.fake.listings[lid]["description"]


def test_saves_latest_snapshot_and_a_timestamped_backup(shop):
    shop.run("export")
    backups = os.listdir(shop.path("backups"))
    assert "latest_export.json" in backups
    assert any(n.startswith("export_") for n in backups)
    with open(shop.path("backups/latest_export.json"), encoding="utf-8") as f:
        snap = json.load(f)
    assert len(snap["listings"]) == 10 and len(snap["inventories"]) == 10


def test_creates_an_empty_new_listings_sheet_once(shop):
    shop.run("export")
    assert shop.read_csv("new_listings.csv") == []
    shop.write_csv("new_listings.csv", [{"template_listing_id": "1", "title": "Mine"}], eb.NEW_COLS)
    shop.run("export")
    assert shop.read_csv("new_listings.csv")[0]["title"] == "Mine"  # not overwritten


def test_only_reads_never_writes(shop):
    shop.run("export")
    assert shop.fake.writes == []


def test_pages_through_a_full_size_shop(tmp_path, monkeypatch, capsys):
    fake = FakeEtsy()
    fake.seed_sample_shop(extra=437)  # 447 listings, like TheLeopardsPrints
    shop = make_shop(fake, tmp_path, monkeypatch, capsys)
    r = shop.run("export")
    assert r.code == 0, r
    assert len(shop.read_csv("listings.csv")) == 447
    offsets = [q["params"]["offset"] for q in fake.requests
               if q["path"].endswith("/listings") and q["params"]["state"] == "active"]
    assert offsets == [0, 100, 200, 300, 400]


def test_waits_between_every_request(shop):
    shop.run("export")
    assert shop.sleeps.count(eb.PAUSE) == len(shop.fake.requests)


def test_a_listing_whose_prices_wont_download_is_reported_not_fatal(shop):
    lid = shop.ids("leopard")
    shop.fake.fail_next("GET", rf"/listings/{lid}/inventory", 404, "Not found")
    r = shop.run("export")
    assert r.code == 0, r
    assert f"couldn't download prices for listing {lid}" in r.out
    assert str(lid) in {row["listing_id"] for row in shop.read_csv("listings.csv")}
    assert str(lid) not in {row["listing_id"] for row in shop.read_csv("variations.csv")}


def test_no_edits_means_nothing_to_change(shop):
    """The spreadsheets must read back exactly as written, or every export
    would produce bogus changes."""
    shop.run("export")
    r = shop.run("apply", "--go")
    assert "Nothing to change" in r.out, r
    assert shop.fake.writes == []


def test_remembers_the_shop_name(shop):
    shop.run("export")
    with open(shop.path("backups/latest_export.json"), encoding="utf-8") as f:
        assert json.load(f)["shop_name"] == "TheLeopardsPrints"
