"""The privacy policy has to stay true to what the tool really does."""
import os

import etsy_bulk as eb
import etsy_web


def policy():
    with open(os.path.join(etsy_web.WEB_DIR, "privacy.html"), encoding="utf-8") as f:
        return f.read()


def test_the_policy_matches_the_permissions_we_ask_etsy_for():
    # Asking for more (orders, buyers, email...) means updating web/privacy.html first.
    assert set(eb.SCOPES.split()) == {"listings_r", "listings_w", "shops_r"}


def test_the_policy_matches_how_long_logins_last():
    assert etsy_web.SESSION_SECONDS == 30 * 24 * 3600 and "up to 30 days" in policy()


def test_the_policy_carries_etsys_trademark_notice():
    assert ("The term 'Etsy' is a trademark of Etsy, Inc. This application uses the Etsy API "
            "but is not endorsed or certified by Etsy, Inc.") in policy()


def test_the_policy_page_loads_nothing_from_other_sites():
    page = policy()
    assert "<script" not in page and "src=" not in page and "<link" not in page
