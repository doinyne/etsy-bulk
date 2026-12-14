"""The Etsy API client: sign-in tokens, retries, pacing and plain-English errors."""
import json
import os

import pytest

import etsy_bulk as eb


@pytest.fixture
def etsy(shop):
    return eb.Etsy(eb.load_config())


def test_finds_the_shop_from_the_signed_in_user(shop, etsy):
    assert etsy.shop_id == shop.fake.shop_id


def test_expired_token_is_refreshed_before_calling(shop, etsy):
    etsy.tok["expires_at"] = 0
    etsy.call("GET", f"/listings/{shop.ids('leopard')}")
    with open(shop.path("tokens.json"), encoding="utf-8") as f:
        assert json.load(f)["access_token"] == shop.fake.access_token


def test_shop_is_still_found_after_a_refresh(shop, etsy):
    etsy.tok["expires_at"] = 0
    etsy.call("GET", f"/listings/{shop.ids('leopard')}")
    assert "." not in etsy.tok["access_token"]  # refreshed tokens lack the user id
    assert eb.Etsy(eb.load_config()).shop_id == shop.fake.shop_id


def test_rejected_token_is_refreshed_and_the_call_retried(shop, etsy):
    shop.fake.revoke_access_token()
    assert etsy.call("GET", f"/listings/{shop.ids('leopard')}")["title"]


def test_refresh_refused_tells_the_user_to_sign_in_again(shop, etsy):
    etsy.tok["expires_at"] = 0
    etsy.tok["refresh_token"] = "revoked"
    with pytest.raises(SystemExit, match="sign-in has expired"):
        etsy.call("GET", "/listings/1")


def test_wrong_shared_secret_is_explained(shop):
    cfg = eb.load_config()
    cfg["shared_secret"] = "wrong"
    with pytest.raises(eb.EtsyError, match="isn't allowed to do that"):
        eb.Etsy(cfg).call("GET", f"/listings/{shop.ids('leopard')}")


def test_rate_limit_waits_longer_each_time_then_succeeds(shop, etsy):
    shop.fake.fail_next("GET", r"/listings/\d+", 429, "Too many requests", times=2)
    assert etsy.call("GET", f"/listings/{shop.ids('leopard')}")["title"]
    assert [s for s in shop.sleeps if s != eb.PAUSE] == [2, 4]


def test_etsy_outage_on_a_read_is_retried(shop, etsy):
    shop.fake.fail_next("GET", r"/listings/\d+", 503, "Service unavailable")
    assert etsy.call("GET", f"/listings/{shop.ids('leopard')}")["title"]


def test_gives_up_after_five_tries_with_a_plain_message(shop, etsy):
    shop.fake.fail_next("GET", r"/listings/\d+", 500, "Down", times=5)
    with pytest.raises(eb.EtsyError, match="Wait a few minutes and try again"):
        etsy.call("GET", f"/listings/{shop.ids('leopard')}")


def test_failed_create_is_not_retried_so_no_duplicate_drafts(shop, etsy):
    shop.fake.fail_next("POST", r"/shops/\d+/listings", 500, "Down")
    with pytest.raises(eb.EtsyError):
        etsy.call("POST", f"/shops/{etsy.shop_id}/listings", data={})
    assert len([r for r in shop.fake.requests if r["method"] == "POST"]) == 1


def test_network_error_on_a_read_is_retried(shop, etsy, monkeypatch):
    calls = []
    real = shop.fake.request

    def flaky(*a, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise eb.requests.ConnectionError("network down")
        return real(*a, **kw)

    monkeypatch.setattr(shop.fake, "request", flaky)
    assert etsy.call("GET", f"/listings/{shop.ids('leopard')}")["title"]


def test_network_error_message_is_plain(shop, etsy, monkeypatch):
    shop_id = etsy.shop_id

    def down(*a, **kw):
        raise eb.requests.ConnectionError("Max retries exceeded with url ...")
    monkeypatch.setattr(shop.fake, "request", down)
    with pytest.raises(eb.EtsyError) as e:
        etsy.call("POST", f"/shops/{shop_id}/listings", data={})
    assert str(e.value) == "Couldn't reach Etsy. Check your internet connection"
    assert "Max retries" in e.value.detail


def test_inventory_prices_sent_as_numbers(shop, etsy):
    """Etsy returns {amount, divisor} but wants a plain number back."""
    lid = shop.ids("leopard")
    body = eb.inventory_to_put_body(etsy.inventory(lid))
    assert body["products"][0]["offerings"][0]["price"] == 12.0
    etsy.call("PUT", f"/listings/{lid}/inventory", json=body)  # the fake rejects dict prices
    assert shop.fake.variation(lid, Size="A4")["price"] == 12.0


def test_not_signed_in(shop):
    os.remove(shop.path("tokens.json"))
    r = shop.run("export")
    assert r.code == 1 and "python etsy_bulk.py auth" in r.out


def test_missing_config(shop):
    os.remove(shop.path("config.json"))
    r = shop.run("export")
    assert r.code == 1 and "keys aren't set up yet" in r.out


def test_unexpected_problem_is_saved_for_the_developer(shop, monkeypatch):
    """E.g. Etsy replies in a format the tool doesn't expect: a plain message for the
    shop owner, the technical details in a file for whoever maintains the tool."""
    shop.run("export")
    shop.edit_listing(shop.ids("leopard"), title="x")
    monkeypatch.setattr(eb, "listing_row", lambda *a: 1 / 0)
    r = shop.run("apply")
    assert r.code == 1 and "Something unexpected went wrong" in r.out
    [name] = [n for n in os.listdir(shop.path("logs")) if n.startswith("error_")]
    with open(shop.path(f"logs/{name}"), encoding="utf-8") as f:
        assert "ZeroDivisionError" in f.read()


def test_sign_in(shop, monkeypatch):
    """The whole sign-in: browser link, local callback, PKCE code exchange."""
    import socket
    os.remove(shop.path("tokens.json"))
    with socket.socket() as s:
        s.bind(("localhost", 0))
        port = s.getsockname()[1]
    cfg = eb.load_config() | {"redirect_uri": f"http://localhost:{port}/oauth/redirect"}
    with open(shop.path("config.json"), "w", encoding="utf-8") as f:
        json.dump(cfg, f)
    r = shop.run("auth")
    assert r.code == 0 and "Signed in" in r.out, r
    with open(shop.path("tokens.json"), encoding="utf-8") as f:
        assert json.load(f)["access_token"] == shop.fake.access_token
