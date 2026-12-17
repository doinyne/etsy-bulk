"""The privacy policy has to stay true to what the tool really does."""
import os
import re
import time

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


def web_file(name):
    with open(os.path.join(etsy_web.WEB_DIR, name), encoding="utf-8") as f:
        return f.read()


def test_etsys_trademark_notice_is_shown_word_for_word():
    # From Etsy's API terms of 5 November 2026, section 1
    notice = ("The term 'Etsy' is a trademark of Etsy, Inc. This Application uses Etsy's API, "
              "but is not endorsed or certified by Etsy.")
    assert etsy_web.ETSY_NOTICE == notice and notice in etsy_web.login_page().decode()
    assert all(notice in web_file(f) for f in ("privacy.html", "terms.html", "terms.js"))


def test_the_terms_have_what_etsy_asks_for():
    page = web_file("terms.html")
    disclaimer = ('THIS APPLICATION IS SOLELY PROVIDED BY DEAN LEWIS (THE "APPLICATION DEVELOPER"). YOU ACKNOWLEDGE THAT ETSY, INC. AND ITS '
                  "AFFILIATES ARE NOT THE APPLICATION DEVELOPER, DO NOT PROVIDE THE APPLICATION SERVICE, AND MAKE NO WARRANTIES OF ANY "
                  "KIND WITH RESPECT TO THE APPLICATION OR DATA ACCESSED THROUGH IT.")
    assert disclaimer in page and disclaimer in web_file("terms.js")
    assert "mailto:" in page and "at least 30 days' notice" in page
    made = time.strptime(re.search(r"Last updated: (.+?)<", page)[1], "%d %B %Y")
    assert time.strftime("%Y-%m-%d", made) == etsy_web.TERMS_VERSION  # change both together, so people are asked again
    for target in re.findall(r'href="#([^"]+)"', page):
        assert f'id="{target}"' in page


def test_breaches_are_reported_as_fast_as_etsy_asks():
    plan = os.path.join(os.path.dirname(etsy_web.WEB_DIR), "docs", "data-breach-plan.md")
    with open(plan, encoding="utf-8") as f:
        text = f.read()
    assert "dpo@etsy.com" in text and "24 hours" in text and "within 24 hours" in policy()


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
