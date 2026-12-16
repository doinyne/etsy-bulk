"""New listings made from scratch, and the photos behind a listing's Preview tab."""
import base64
import time

import pytest

import etsy_bulk as eb
from fake_etsy import PRINT_PARTNER, READINESS_STANDARD, RETURN_POLICY, SHIPPING_PROFILE
from test_web import downloaded, listing, web  # noqa: F401  (fixtures)


def item(**changes):
    new = {"type": "physical", "title": "Golden Moon Print", "description": "A moon.\r\nOn paper.", "tags": ["moon print"],
           "section": "Animal Wall Art", "images": [],
           "sizes": [{"name": "A4", "price": "12", "quantity": "20", "sku": ""},
                     {"name": "A3", "price": "£18.50", "quantity": "5", "sku": "MOON-A3"}],
           "category": "2078", "who_made": "i_did", "when_made": "made_to_order", "delivery": str(SHIPPING_PROFILE),
           "processing": str(READINESS_STANDARD), "partner": str(PRINT_PARTNER), "returns": str(RETURN_POLICY), "renew": False}
    return {**new, **changes}


def problems(web, **changes):  # noqa: F811
    return " ".join(web.post("/api/check-scratch", {"item": item(**changes)})["problems"])


def make(web, **changes):  # noqa: F811
    job = web.run_job("/api/create-scratch", {"item": item(**changes)})
    [made] = job["result"]["created"]
    return int(made["listing_id"])


def test_setup_lists_what_the_shop_can_use(downloaded):  # noqa: F811
    s = downloaded.get("/api/shop-setup")
    assert [p["name"] for p in s["delivery"]] == ["Royal Mail Tracked", "Large prints by courier"]  # not the deleted one
    assert s["processing"] == [{"id": READINESS_STANDARD, "name": "Made to order: 3 - 5 days"}]
    assert s["partners"][0]["name"] == "PrintShrimp"
    assert s["returns"][0]["name"] == "Returns and exchanges within 30 days"
    assert {"id": 2078, "name": "Art & Collectibles > Prints > Digital Prints"} in s["categories"]
    asked = len(downloaded.shop.fake.requests)
    downloaded.get("/api/shop-setup")
    assert len(downloaded.shop.fake.requests) == asked  # remembered
    downloaded.get("/api/shop-setup?fresh=1")
    assert len(downloaded.shop.fake.requests) > asked


def test_a_listing_with_sizes(downloaded):  # noqa: F811
    photo = base64.b64encode(b"\xff\xd8" + b"x" * 50).decode()
    path = downloaded.post("/api/upload", {"name": "moon.jpg", "data": photo})["path"]
    lid = make(downloaded, images=[path])
    fake = downloaded.shop.fake
    made = fake.listings[lid]
    assert (made["state"], made["title"], made["description"]) == ("draft", "Golden Moon Print", "A moon.\nOn paper.")
    assert (made["taxonomy_id"], made["shipping_profile_id"], made["return_policy_id"]) == (2078, SHIPPING_PROFILE, RETURN_POLICY)
    assert made["production_partner_ids"] == [PRINT_PARTNER] and made["should_auto_renew"] is False
    assert fake.variation(lid, Size="A4") == {"sku": "", "price": 12.0, "quantity": 20, "is_enabled": True,
                                              "readiness_state_id": READINESS_STANDARD}
    assert fake.variation(lid, Size="A3")["price"] == 18.5 and fake.variation(lid, Size="A3")["sku"] == "MOON-A3"
    assert [i["filename"] for i in fake.images[lid]] == ["moon.jpg"]
    assert listing(downloaded, lid)["section"] == "Animal Wall Art"  # in My Shop straight away


def test_one_price_and_no_sizes(downloaded):  # noqa: F811
    lid = make(downloaded, sizes=[{"name": "", "price": "9.5", "quantity": "3", "sku": "ONE"}])
    assert downloaded.shop.fake.variation(lid)["sku"] == "ONE"
    assert downloaded.shop.fake.variation(lid)["price"] == 9.5


def test_a_digital_download_needs_no_delivery(downloaded):  # noqa: F811
    lid = make(downloaded, type="download", delivery="", processing="", partner="", returns="",
               sizes=[{"name": "", "price": "4", "quantity": "999", "sku": ""}])
    made = downloaded.shop.fake.listings[lid]
    assert made["listing_type"] == "download" and made["shipping_profile_id"] is None


@pytest.mark.parametrize("changes, message", [
    ({"title": " "}, "Give it a title"),
    ({"title": "x" * 141}, "141 characters"),
    ({"description": ""}, "Write a description"),
    ({"tags": ["a tag that is far too long"]}, "over 20 characters"),
    ({"sizes": []}, "Add a price"),
    ({"sizes": [{"name": "A4", "price": "0.1", "quantity": "1"}]}, "£0.20 or more"),
    ({"sizes": [{"name": "A4", "price": "nan", "quantity": "1"}]}, "£0.20 or more"),
    ({"sizes": [{"name": "A4", "price": "5", "quantity": "0"}]}, "from 1 to 999"),
    ({"sizes": [{"name": "A4", "price": "5", "quantity": "inf"}]}, "from 1 to 999"),
    ({"sizes": [{"name": "A4 (tall)", "price": "5", "quantity": "1"}]}, "brackets"),
    ({"sizes": [{"name": n, "price": "5", "quantity": "1"} for n in ("A4", "a4")]}, "two sizes called a4"),
    ({"sizes": [{"name": n, "price": "5", "quantity": "1"} for n in ("A4", "")]}, "Size 2 needs a name"),
    ({"category": "1"}, "Choose a category"),
    ({"delivery": "7003"}, "Choose a delivery profile"),
    ({"processing": ""}, "Choose a processing time"),
    ({"returns": ""}, "Choose a returns policy"),
    ({"partner": "1"}, "print partner"),
    ({"who_made": "a robot"}, "who makes it"),
    ({"section": "Nope"}, "doesn't exist"),
    ({"images": ["images/gone.jpg"]}, "gone missing"),
])
def test_problems_are_explained_and_nothing_is_sent(downloaded, changes, message):  # noqa: F811
    assert message in problems(downloaded, **changes)
    assert "Fix them first" in downloaded.post("/api/create-scratch", {"item": item(**changes)}, expect=400)["error"]
    assert not downloaded.shop.fake.writes


def test_only_photos_added_here_can_be_sent(downloaded):  # noqa: F811
    lid = make(downloaded, images=["../config.json", "/etc/hosts", "config.json"])
    assert downloaded.shop.fake.images[lid] == []


def test_a_refusal_by_etsy_is_reported_and_logged(downloaded):  # noqa: F811
    downloaded.shop.fake.fail_next("POST", r"/shops/\d+/listings", 400, "No thanks")
    job = downloaded.run_job("/api/create-scratch", {"item": item()})
    assert job["result"]["failed"] == 1 and "No thanks" in "\n".join(job["lines"])
    assert downloaded.shop.logs("create")[0]["result"] == "FAILED"


def test_etsy_being_down_is_explained(downloaded):  # noqa: F811
    downloaded.shop.fake.fail_next("GET", r"/shops/\d+/shipping-profiles", 403, "Nope")
    status, out = downloaded.call("GET", "/api/shop-setup")
    assert status == 400 and "Nope" in out["error"]


def test_copying_keeps_the_print_partner_etsy_reports(shop):
    """Etsy answers with production_partners, not the production_partner_ids it's sent."""
    etsy = eb.Etsy(eb.load_config())
    tl = etsy.call("GET", f"/listings/{shop.ids('leopard')}")
    assert "production_partner_ids" not in tl and eb.partner_ids(tl) == [PRINT_PARTNER]


# --- preview photos ----------------------------------------------------------------------
def test_preview_photos_only_come_from_etsy(downloaded, monkeypatch):  # noqa: F811
    lid = downloaded.shop.ids("leopard")
    good = "https://i.etsystatic.com/1/r/il/a.jpg"
    urls = [good, "https://evil.example/a.jpg", "http://i.etsystatic.com/a.jpg", "https://etsystatic.com.evil.example/a.jpg", "javascript:x"]
    monkeypatch.setattr(eb.Etsy, "images", lambda self, i: [{"url_170x135": u, "url_570xN": u} for u in urls])
    assert downloaded.get(f"/api/photos?id={lid}")["photos"] == [{"small": good, "big": good, "alt": ""}]
    assert downloaded.call("GET", "/api/photos?id=999")[0] == 400
    assert downloaded.call("GET", "/api/photos?id=../x")[0] == 400


def test_the_pretend_shops_photos_need_demo_mode(downloaded):  # noqa: F811
    lid = downloaded.shop.ids("leopard")
    assert downloaded.get(f"/api/photos?id={lid}")["photos"] == []
    photo = base64.b64encode(b"\xff\xd8abc").decode()
    downloaded.post("/api/upload", {"name": "moon.jpg", "data": photo})
    assert downloaded.call("GET", "/photos/moon.jpg")[0] == 404
    downloaded.app.demo = True
    assert len(downloaded.get(f"/api/photos?id={lid}")["photos"]) == 2
    assert downloaded.call("GET", "/photos/moon.jpg") == (200, b"\xff\xd8abc")
    assert downloaded.call("GET", "/photos/..%2Fconfig.json")[0] == 404


# --- signing in ----------------------------------------------------------------------------
def test_two_users_of_one_sign_in_dont_refresh_it_twice(shop):
    first, second = eb.Etsy(eb.load_config()), eb.Etsy(eb.load_config())
    for e in (first, second):
        e.tok["expires_at"] = time.time() - 1
    first.call("GET", f"/listings/{shop.ids('leopard')}")
    second.call("GET", f"/listings/{shop.ids('leopard')}")  # a used refresh token would end the sign-in
    assert second.tok["access_token"] == first.tok["access_token"]
