"""The double-click menu: what the shop owner sees in the packaged app."""
import os
import sys

import etsy_bulk as eb


def test_first_run_asks_for_the_etsy_keys(shop):
    os.remove(shop.path("config.json"))
    r = shop.run(typed=["my-keystring", "my-secret", "0"])
    assert "First time here?" in r.out
    cfg = eb.load_config()
    assert (cfg["keystring"], cfg["shared_secret"]) == ("my-keystring", "my-secret")


def test_download_then_preview_and_send_edits(shop):
    shop.run(typed=["2", "0"])
    lid = shop.ids("leopard")
    shop.edit_listing(lid, title="Menu title")
    r = shop.run(typed=["3", "yes", "0"])
    assert r.out.count("Menu title") == 1  # preview shown once, not again when sending
    assert "1 updates succeeded" in r.out
    assert "python etsy_bulk.py" not in r.out  # no command-line instructions in the menu
    assert shop.fake.listings[lid]["title"] == "Menu title"


def test_pressing_enter_at_the_question_sends_nothing(shop):
    shop.run(typed=["2", "0"])
    shop.edit_listing(shop.ids("leopard"), title="Not sent")
    r = shop.run(typed=["3", "", "0"])
    assert "OK, nothing was sent." in r.out
    assert shop.fake.writes == []


def test_create_from_the_menu_asks_first(shop):
    shop.run(typed=["2", "0"])
    shop.write_csv("new_listings.csv", [{
        "template_listing_id": str(shop.ids("fern_no_sizes")), "title": "Moss Print",
        "description": "Moss.", "tags": "", "section": "", "images": ""}], eb.NEW_COLS)
    r = shop.run(typed=["4", "yes", "0"])
    assert "Created 1 draft(s)" in r.out, r


def test_problems_return_to_the_menu_with_menu_wording(shop):
    r = shop.run(typed=["3", "0"])  # sending edits before downloading the shop
    assert "First download your shop: choose 2 (Download my shop) in the menu." in r.out
    assert r.out.rstrip().endswith("Type a number and press Enter:")  # back at the menu


def test_unknown_choice(shop):
    r = shop.run(typed=["9", "0"])
    assert "Please type one of the numbers shown." in r.out


def test_closing_the_input_quits(shop, monkeypatch):
    def closed(prompt=""):
        raise EOFError
    monkeypatch.setattr("builtins.input", closed)
    monkeypatch.setattr(sys, "argv", ["etsy_bulk.py"])
    eb.main()  # returns instead of looping forever


def test_packaged_app_keeps_files_in_documents(shop, monkeypatch, tmp_path):
    home = tmp_path / "Documents" / "Etsy Bulk Tool"
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(eb, "app_home", lambda: str(home))
    r = shop.run(typed=["k", "s", "0"])
    assert str(home) in r.out
    assert (home / "config.json").exists()
