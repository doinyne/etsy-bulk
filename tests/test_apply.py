"""apply: send spreadsheet edits to Etsy, safely."""
import pytest


@pytest.fixture
def shop(shop):
    """The sample shop, already exported."""
    assert shop.run("export").code == 0
    shop.fake.requests.clear()
    return shop


# --- dry run --------------------------------------------------------------------
def test_dry_run_shows_changes_and_sends_nothing(shop):
    shop.edit_listing(shop.ids("leopard"), title="Snow Leopard Woodblock Print")
    shop.edit_variation(shop.ids("leopard"), "Size: A3", price="19.50")
    r = shop.run("apply")
    assert "Snow Leopard Japanese Woodblock Wall Art Print  ->  Snow Leopard Woodblock Print" in r.out
    assert "[Size: A3] price 18.00 -> 19.50" in r.out
    assert "This was a dry run" in r.out
    assert shop.fake.writes == []


def test_apply_before_export_explains_what_to_do(shop):
    import os
    os.remove(shop.path("backups/latest_export.json"))
    r = shop.run("apply")
    assert r.code == 1 and "export" in r.out


# --- listing details --------------------------------------------------------------
def test_sends_title_tags_and_section_changes(shop):
    lid = shop.ids("leopard")
    shop.edit_listing(lid, title="Snow Leopard Print", tags="leopard, snow leopard, japandi",
                      section="Botanical Prints")
    r = shop.run("apply", "--go")
    assert "1 updates succeeded, 0 failed" in r.out, r
    l = shop.fake.listings[lid]
    assert l["title"] == "Snow Leopard Print"
    assert l["tags"] == ["leopard", "snow leopard", "japandi"]
    assert l["shop_section_id"] == shop.fake.section_id("Botanical Prints")
    [patch] = shop.fake.writes
    assert patch["method"] == "PATCH" and set(patch["data"]) == {"title", "tags", "shop_section_id"}


def test_description_with_line_breaks_and_accents(shop):
    lid = shop.ids("unicode")
    shop.edit_listing(lid, description="Nouvelle édition 🐆\n\nNow on 300gsm paper.")
    shop.run("apply", "--go")
    assert shop.fake.listings[lid]["description"] == "Nouvelle édition 🐆\n\nNow on 300gsm paper."


def test_setting_a_listing_active_warns_about_the_fee(shop):
    lid = shop.ids("inactive")
    shop.edit_listing(lid, state="active")
    r = shop.run("apply", "--go")
    assert "listing fee" in r.out
    assert shop.fake.listings[lid]["state"] == "active"


def test_etsy_refusing_a_change_is_explained_and_logged(shop):
    lid = shop.ids("draft")  # has no photos, so Etsy won't publish it
    shop.edit_listing(lid, state="active")
    r = shop.run("apply", "--go")
    assert "Etsy didn't accept this. Etsy's message: A listing needs at least one image" in r.out
    [row] = shop.logs("apply")
    assert row["result"] == "FAILED" and "PATCH" in row["detail"]  # raw detail kept for debugging


def test_one_failure_doesnt_stop_the_rest(shop):
    a, b = shop.ids("leopard"), shop.ids("fern_no_sizes")
    shop.edit_listing(a, title="Leopard A")
    shop.edit_listing(b, title="Fern B")
    shop.fake.fail_next("PATCH", rf"/shops/\d+/listings/{a}", 400, "Something is wrong")
    r = shop.run("apply", "--go")
    assert "1 updates succeeded, 1 failed" in r.out
    assert shop.fake.listings[b]["title"] == "Fern B"
    assert {(row["listing_id"], row["result"]) for row in shop.logs("apply")} == {
        (str(a), "FAILED"), (str(b), "ok")}


# --- prices, quantities, SKUs -------------------------------------------------------
def test_price_change_only_touches_that_size(shop):
    lid = shop.ids("leopard")
    shop.edit_variation(lid, "Size: A3", price="19.50")
    r = shop.run("apply", "--go")
    assert "1 updates succeeded" in r.out, r
    assert shop.fake.variation(lid, Size="A3")["price"] == 19.50
    assert shop.fake.variation(lid, Size="A4")["price"] == 12.00
    assert shop.fake.variation(lid, Size="A3")["sku"] == "LEO-A3"
    assert shop.fake.variation(lid, Size="A3")["readiness_state_id"] is not None


def test_quantity_sku_and_availability(shop):
    lid = shop.ids("leopard")
    for size in ("A4", "A3"):  # quantity is shared by all sizes on this listing
        shop.edit_variation(lid, f"Size: {size}", quantity="3")
    shop.edit_variation(lid, "Size: A2", quantity="3", sku="LEO-A2-NEW", is_enabled="no")
    r = shop.run("apply", "--go")
    assert "1 updates succeeded" in r.out, r
    v = shop.fake.variation(lid, Size="A2")
    assert (v["quantity"], v["sku"], v["is_enabled"]) == (3, "LEO-A2-NEW", False)


def test_prices_with_pound_sign_or_whole_numbers_are_understood(shop):
    lid = shop.ids("leopard")
    shop.edit_variation(lid, "Size: A4", price="£13")
    shop.run("apply", "--go")
    assert shop.fake.variation(lid, Size="A4")["price"] == 13.00


def test_listing_with_size_and_frame_options(shop):
    lid = shop.ids("framed")
    shop.edit_variation(lid, "Size: A4 | Frame: Black", price="31.00")
    shop.run("apply", "--go")
    assert shop.fake.variation(lid, Size="A4", Frame="Black")["price"] == 31.00
    assert shop.fake.variation(lid, Size="A4", Frame="Unframed")["price"] == 14.00


def test_one_price_listing_needs_every_size_changed_together(shop):
    lid = shop.ids("fox_one_price")
    shop.edit_variation(lid, "Size: A3", price="17.00")
    r = shop.run("apply", "--go")
    assert "one price for all its options" in r.out
    assert shop.fake.writes == []

    shop.edit_variation(lid, "Size: A4", price="17.00")
    r = shop.run("apply", "--go")
    assert "1 updates succeeded" in r.out, r
    assert shop.fake.variation(lid, Size="A4")["price"] == shop.fake.variation(lid, Size="A3")["price"] == 17.0


def test_one_quantity_for_all_options_is_enforced(shop):
    lid = shop.ids("leopard")  # quantity doesn't vary by size on this listing
    shop.edit_variation(lid, "Size: A4", quantity="4")
    r = shop.run("apply")
    assert "one quantity for all its options" in r.out


def test_sold_out_listing_can_be_restocked(shop):
    lid = shop.ids("sold_out")
    shop.edit_variation(lid, "Size: A4", quantity="5")
    shop.edit_variation(lid, "Size: A3", quantity="5")
    r = shop.run("apply", "--go")
    assert "1 updates succeeded" in r.out, r
    assert shop.fake.variation(lid, Size="A4")["quantity"] == 5


# --- checks before sending ---------------------------------------------------------
@pytest.mark.parametrize("sheet, change, message", [
    ("listings", {"title": "x" * 141}, "title is 141 characters (Etsy max is 140)"),
    ("listings", {"tags": ", ".join(f"tag{i}" for i in range(14))}, "14 tags (Etsy max is 13)"),
    ("listings", {"tags": "a perfectly fine tag, this tag is far too long"}, "is over 20 characters"),
    ("listings", {"section": "Space Art"}, "section 'Space Art' doesn't exist"),
    ("listings", {"state": "expired"}, "state can only be changed to active or inactive"),
    ("variations", {"price": "0.10"}, "below Etsy's minimum of 0.20"),
    ("variations", {"price": "twelve"}, "price 'twelve' isn't a number"),
    ("variations", {"quantity": "1000"}, "must be between 0 and 999"),
    ("variations", {"quantity": "2.5"}, "quantity '2.5' isn't a whole number"),
])
def test_bad_rows_are_skipped_with_a_reason(shop, sheet, change, message):
    lid = shop.ids("leopard")
    if sheet == "listings":
        shop.edit_listing(lid, **change)
    else:
        shop.edit_variation(lid, "Size: A3", **change)
    r = shop.run("apply", "--go")
    assert "will be SKIPPED" in r.out and message in r.out, r
    assert shop.fake.writes == []


def test_a_size_that_doesnt_exist_is_skipped(shop):
    lid = shop.ids("leopard")
    shop.edit_variation(lid, "Size: A2", variation="Size: A1", price="40")
    r = shop.run("apply", "--go")
    assert "wasn't found" in r.out
    assert shop.fake.writes == []


# --- never overwrite newer changes ---------------------------------------------------
def test_skips_listing_whose_details_changed_on_etsy_after_export(shop):
    a, b = shop.ids("leopard"), shop.ids("fern_no_sizes")
    shop.edit_listing(a, title="My new title")
    shop.edit_listing(b, title="Fern B")
    shop.fake.listings[a]["title"] = "Owner changed this on Etsy"
    r = shop.run("apply", "--go")
    assert "the title was changed on Etsy since your export" in r.out
    assert shop.fake.listings[a]["title"] == "Owner changed this on Etsy"
    assert shop.fake.listings[b]["title"] == "Fern B"


def test_changes_on_etsy_to_other_fields_dont_block(shop):
    lid = shop.ids("leopard")
    shop.edit_listing(lid, title="My new title")
    shop.fake.listings[lid]["description"] = "Changed on Etsy"
    shop.run("apply", "--go")
    assert shop.fake.listings[lid]["title"] == "My new title"
    assert shop.fake.listings[lid]["description"] == "Changed on Etsy"


def test_skips_prices_changed_on_etsy_after_export(shop):
    lid = shop.ids("leopard")
    shop.edit_variation(lid, "Size: A3", price="19.50")
    shop.fake.inventories[lid]["products"][0]["offerings"][0]["price"]["amount"] = 1300
    r = shop.run("apply", "--go")
    assert "prices or sizes were changed on Etsy since your export" in r.out
    assert shop.fake.variation(lid, Size="A3")["price"] == 18.00


def test_sent_changes_stop_being_pending(shop):
    lid = shop.ids("leopard")
    shop.edit_listing(lid, title="My new title")
    shop.edit_variation(lid, "Size: A3", price="19.50")
    assert "2 updates succeeded, 0 failed" in shop.run("apply", "--go").out
    shop.fake.requests.clear()
    r = shop.run("apply", "--go")
    assert "Nothing to change" in r.out, r
    assert shop.fake.writes == []


def test_failed_changes_stay_pending(shop):
    lid = shop.ids("leopard")
    shop.edit_listing(lid, title="Try again later")
    shop.fake.fail_next("PATCH", rf"/shops/\d+/listings/{lid}", 400, "Nope")
    shop.run("apply", "--go")
    r = shop.run("apply", "--go")
    assert "1 updates succeeded" in r.out, r
    assert shop.fake.listings[lid]["title"] == "Try again later"


def test_changes_already_on_etsy_arent_resent(shop):
    """If the tool stopped after sending but before saving its records, the next
    run must notice the changes are already on Etsy, not resend or complain."""
    import shutil
    lid = shop.ids("leopard")
    shutil.copy(shop.path("backups/latest_export.json"), shop.path("old.json"))
    shop.edit_listing(lid, title="My new title")
    shop.edit_variation(lid, "Size: A3", price="19.50")
    shop.run("apply", "--go")
    shutil.copy(shop.path("old.json"), shop.path("backups/latest_export.json"))
    shop.fake.requests.clear()
    r = shop.run("apply", "--go")
    assert "0 updates succeeded, 0 failed, 2 were already done" in r.out, r
    assert shop.fake.writes == []


def test_progress_is_reported(shop, monkeypatch):
    import etsy_bulk as eb
    seen = []
    monkeypatch.setattr(eb, "progress", lambda done, total: seen.append((done, total)))
    shop.edit_listing(shop.ids("leopard"), title="A")
    shop.edit_listing(shop.ids("fern_no_sizes"), title="B")
    shop.run("apply", "--go")
    assert seen == [(1, 2), (2, 2)]


def test_every_write_is_logged(shop):
    lid = shop.ids("leopard")
    shop.edit_listing(lid, title="Logged title")
    shop.edit_variation(lid, "Size: A3", price="19.50")
    shop.run("apply", "--go")
    rows = shop.logs("apply")
    assert [(r["listing_id"], r["what"], r["result"]) for r in rows] == [
        (str(lid), "details: title", "ok"), (str(lid), "price/qty/sku", "ok")]
