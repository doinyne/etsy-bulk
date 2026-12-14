"""create: make new draft listings from new_listings.csv, copying a template listing."""
import os

import pytest

import etsy_bulk as eb
from fake_etsy import PRINT_PARTNER, READINESS_STANDARD, SHIPPING_PROFILE


@pytest.fixture
def shop(shop):
    assert shop.run("export").code == 0
    os.makedirs(shop.path("images"))
    for name, size in (("fox1.jpg", 2048), ("fox2.jpg", 1024)):
        with open(shop.path(f"images/{name}"), "wb") as f:
            f.write(b"\xff\xd8" + b"x" * (size - 2))
    shop.fake.requests.clear()
    return shop


def new_rows(shop, *rows):
    full = [{c: "" for c in eb.NEW_COLS} | r for r in rows]
    shop.write_csv("new_listings.csv", full, eb.NEW_COLS)


def fox(shop, **overrides):
    return {"template_listing_id": str(shop.ids("leopard")),
            "title": "Fox in Snow Japanese Woodblock Style Wall Art Print",
            "description": "A fox in the snow.\n\nPrinted on 260gsm paper.",
            "tags": "fox print, japandi art, woodblock print",
            "section": "Animal Wall Art",
            "images": "images/fox1.jpg|images/fox2.jpg"} | overrides


def created(shop):
    return [l for lid, l in shop.fake.listings.items() if lid > max(shop.fake.ids.values())]


def test_dry_run_sends_nothing(shop):
    new_rows(shop, fox(shop))
    r = shop.run("create")
    assert "1 new listing(s) ready to create as DRAFTS" in r.out
    assert "This was a dry run" in r.out
    assert shop.fake.writes == []


def test_creates_a_draft_copying_the_template(shop):
    new_rows(shop, fox(shop))
    r = shop.run("create", "--go")
    assert "Created 1 draft(s), 0 failed" in r.out, r
    [l] = created(shop)
    assert l["state"] == "draft"
    assert l["title"] == "Fox in Snow Japanese Woodblock Style Wall Art Print"
    assert l["description"] == "A fox in the snow.\n\nPrinted on 260gsm paper."
    assert l["tags"] == ["fox print", "japandi art", "woodblock print"]
    assert l["shop_section_id"] == shop.fake.section_id("Animal Wall Art")
    assert l["shipping_profile_id"] == SHIPPING_PROFILE
    assert l["production_partner_ids"] == [PRINT_PARTNER]
    nid = l["listing_id"]
    sizes = [shop.fake.variation(nid, Size=s) for s in ("A4", "A3", "A2")]
    assert [v["price"] for v in sizes] == [12.0, 18.0, 25.0]
    assert all(v["sku"] == "" for v in sizes)  # template SKUs aren't duplicated
    assert all(v["readiness_state_id"] == READINESS_STANDARD for v in sizes)
    assert [(i["rank"], i["filename"], i["size"]) for i in shop.fake.images[nid]] == [
        (1, "fox1.jpg", 2048), (2, "fox2.jpg", 1024)]


def test_blank_tags_and_section_copy_the_template(shop):
    new_rows(shop, fox(shop, tags="", section=""))
    shop.run("create", "--go")
    [l] = created(shop)
    assert l["tags"] == ["leopard print", "woodblock print", "japandi art"]
    assert l["shop_section_id"] == shop.fake.section_id("Animal Wall Art")


def test_template_without_sizes(shop):
    new_rows(shop, fox(shop, template_listing_id=str(shop.ids("fern_no_sizes")), images=""))
    r = shop.run("create", "--go")
    assert "Created 1 draft(s)" in r.out, r
    [l] = created(shop)
    assert shop.fake.variation(l["listing_id"])["price"] == 9.50
    assert not any(w["method"] == "PUT" for w in shop.fake.writes)


def test_digital_download_template_reminds_to_add_files(shop):
    new_rows(shop, fox(shop, template_listing_id=str(shop.ids("download")), images=""))
    shop.run("create", "--go")
    [l] = created(shop)
    assert l["listing_type"] == "download"
    [row] = shop.logs("create")
    assert "add the download files" in row["detail"]


def test_template_without_processing_profile_is_explained(shop):
    lid = shop.ids("leopard")
    for p in shop.fake.inventories[lid]["products"]:
        p["offerings"][0].pop("readiness_state_id")
    new_rows(shop, fox(shop))
    r = shop.run("create", "--go")
    assert "has no processing time (processing profile) set" in r.out
    assert shop.fake.writes == []


@pytest.mark.parametrize("change, message", [
    ({"images": "images/missing.jpg"}, "image not found: images/missing.jpg"),
    ({"description": ""}, "description is empty"),
    ({"template_listing_id": ""}, "template_listing_id is empty"),
    ({"section": "Space Art"}, "section 'Space Art' doesn't exist"),
    ({"title": "x" * 141}, "title is 141 characters"),
    ({"images": "|".join(["images/fox1.jpg"] * 21)}, "more than 20 images"),
])
def test_bad_rows_are_skipped_with_a_reason(shop, change, message):
    new_rows(shop, fox(shop, **change))
    r = shop.run("create", "--go")
    assert message in r.out, r
    assert shop.fake.writes == []


def test_good_rows_still_go_when_another_is_bad(shop):
    new_rows(shop, fox(shop), fox(shop, title="Hare Print", description=""))
    r = shop.run("create", "--go")
    assert "Created 1 draft(s)" in r.out and "description is empty" in r.out


def test_image_upload_failure_names_the_half_made_draft(shop):
    new_rows(shop, fox(shop))
    shop.fake.fail_next("POST", r"/shops/\d+/listings/\d+/images", 500, "Upload broke")
    r = shop.run("create", "--go")
    [l] = created(shop)
    assert f"draft {l['listing_id']} was created, but not finished" in r.out
    assert "Created 0 draft(s), 1 failed" in r.out


def test_image_upload_retried_after_rate_limit_sends_the_whole_file(shop):
    new_rows(shop, fox(shop))
    shop.fake.fail_next("POST", r"/shops/\d+/listings/\d+/images", 429, "Too many requests")
    r = shop.run("create", "--go")
    assert "Created 1 draft(s)" in r.out, r
    [l] = created(shop)
    assert [i["size"] for i in shop.fake.images[l["listing_id"]]] == [2048, 1024]


def test_first_run_without_the_sheet_makes_an_empty_one(shop):
    os.remove(shop.path("new_listings.csv"))
    r = shop.run("create")
    assert "Made an empty new_listings.csv" in r.out
    assert shop.read_csv("new_listings.csv") == []


def test_new_draft_shows_up_in_the_spreadsheets_straight_away(shop):
    new_rows(shop, fox(shop))
    shop.run("create", "--go")
    [l] = created(shop)
    row = next(r for r in shop.read_csv("listings.csv") if r["listing_id"] == str(l["listing_id"]))
    assert row["state"] == "draft" and row["title"].startswith("Fox in Snow")
    sizes = [r["variation"] for r in shop.read_csv("variations.csv") if r["listing_id"] == str(l["listing_id"])]
    assert sizes == ["Size: A4", "Size: A3", "Size: A2"]
    assert "Nothing to change" in shop.run("apply").out  # and it isn't a pending change


def test_checks_report_problems_per_row():
    import etsy_bulk as eb
    todo, bad = eb.check_new_listings(
        [{"template_listing_id": "1", "title": "Fine", "description": "ok"},
         {"template_listing_id": "", "title": "Broken", "description": ""}], {})
    assert len(todo) == 1
    assert bad == [(3, "Broken", ["template_listing_id is empty", "description is empty"])]
