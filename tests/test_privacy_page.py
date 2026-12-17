"""The privacy policy has to stay true to what the tool really does."""
import os
import re

import etsy_ai
import etsy_bulk as eb
import etsy_web


def policy():
    with open(os.path.join(etsy_web.WEB_DIR, "privacy.html"), encoding="utf-8") as f:
        return f.read()


def test_the_policy_matches_the_permissions_we_ask_etsy_for():
    # Asking for more (orders, buyers, email...) means updating web/privacy.html first.
    assert set(eb.SCOPES.split()) == {"listings_r", "listings_w", "shops_r"}


def test_the_policy_matches_how_long_logins_last():
    assert etsy_web.SESSION_SECONDS == 30 * 24 * 3600 and "Up to 30 days" in policy()
    assert etsy_web.LOCKOUT_SECONDS == 15 * 60 and "for 15 minutes" in policy()


def test_the_policy_carries_etsys_trademark_notice():
    assert ("The term 'Etsy' is a trademark of Etsy, Inc. This application uses the Etsy API "
            "but is not endorsed or certified by Etsy, Inc.") in policy()


def test_the_policy_page_loads_nothing_from_other_sites():
    page = policy()
    assert "<script" not in page
    loaded = re.findall(r'<(?:link|img)[^>]*(?:href|src)="([^"]+)"', page)
    assert loaded and all(re.match(r"/[^/]", url) for url in loaded), loaded  # only our own files


def test_the_policy_names_every_cookie_and_browser_setting():
    scripts = ""
    for name in os.listdir(etsy_web.WEB_DIR):
        if name.endswith(".js"):
            with open(os.path.join(etsy_web.WEB_DIR, name), encoding="utf-8") as f:
                scripts += f.read()
    used = set(re.findall(r'(?:local|session)Storage\.\w+\("([^"]+)"', scripts))
    assert used and "document.cookie" not in scripts
    for name in used | {etsy_web.SESSION_COOKIE}:
        assert name in policy(), f"{name} is missing from web/privacy.html"


def test_the_policy_is_finished_and_its_contents_links_work():
    page = policy()
    assert "<mark>" not in page and not re.search(r"\[[A-Z ]+\]", page)
    for target in re.findall(r'href="#([^"]+)"', page):
        assert f'id="{target}"' in page


def test_the_policy_names_every_ai_company_that_can_be_connected():
    # Adding one means saying in web/privacy.html what it receives and linking its policy.
    part = policy().split('id="ai"')[1].split("<h2")[0]
    names = {"openrouter": "openrouter.ai/privacy", "openai": "openai.com/policies", "gemini": "policies.google.com", "claude": "anthropic.com/legal/privacy"}
    assert set(etsy_ai.PROVIDERS) - {"custom"} == set(names)
    assert all(link in part for link in names.values())
