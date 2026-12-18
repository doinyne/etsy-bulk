"""Design Studio: the user's own AI account, with pretend AI companies. Nothing here goes online."""
import base64
import json
import os
import stat
import time

import pytest

import etsy_ai
import etsy_bulk as eb
from test_library import jpeg, png, raw
from test_web import web  # noqa: F401  (fixture)
from test_web_login import hosted  # noqa: F401  (fixture)

KEY = "sk-secret-123"
b64 = lambda data: base64.b64encode(data).decode()


class Reply:
    def __init__(self, body, status=200):
        self.status_code, self.data = status, body if isinstance(body, bytes) else json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *a):
        pass

    def iter_content(self, n):
        return (self.data[i:i + n] for i in range(0, len(self.data), n))


@pytest.fixture
def company(monkeypatch):
    """Answers as the AI companies' documentation says they do. Change .answers to misbehave."""
    class Company:
        calls = []
        answers = {
            "https://api.openai.com/v1/models": {"data": [{"id": i} for i in (
                "gpt-5.5", "gpt-image-1.5", "gpt-image-2.5-flare", "gpt-image-2.5-flare-2026-09-08", "dall-e-3")]},
            "https://api.openai.com/v1/images/generations": {"data": [{"b64_json": b64(png(1024, 1536))}]},
            "https://api.openai.com/v1/images/edits": {"data": [{"b64_json": b64(png(1024, 1536))}]},
            "https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000": {"models": [
                {"name": "models/gemini-nano-banana-3", "displayName": "Nano Banana 3"},
                {"name": "models/gemini-3.1-flash-lite-image"}, {"name": "models/gemini-3-pro"}]},
            "https://generativelanguage.googleapis.com/v1beta/interactions": {"steps": [
                {"type": "thought", "content": [{"type": "image", "data": b64(jpeg(5, 5))}]},
                {"type": "model_output", "content": [{"type": "text", "text": "Here"}, {"type": "image", "data": b64(jpeg(1752, 2336))}]}]},
            "https://api.anthropic.com/v1/models/claude-opus-5-5": {"id": "claude-opus-5-5"},
            "https://api.anthropic.com/v1/messages": {"stop_reason": "end_turn", "content": [
                {"type": "thinking", "thinking": ""}, {"type": "text", "text": "A bold leopard at dusk."}]},
            "https://api.openai.com/v1/responses": {"status": "completed", "output": [
                {"type": "reasoning", "summary": []}, {"type": "message", "content": [{"type": "output_text", "text": "One"}]}]},
            "https://openrouter.ai/api/v1/responses": {"output": [{"type": "message", "content": [{"type": "output_text", "text": "Two"}]}]},
            "https://openrouter.ai/api/v1/key": {"data": {}},
            "https://openrouter.ai/api/v1/images/models": {"data": [
                {"id": "a/big", "name": "Big", "supported_parameters": {"aspect_ratio": {"values": ["1:1", "2:3", "9:16"]}, "resolution": {"values": ["512", "1K", "4K"]}}},
                {"id": "a/plain", "name": "Plain", "supported_parameters": {"aspect_ratio": {"values": ["1:1"]}, "input_references": {"min": 0, "max": 16}}},
                {"id": "a/vector", "name": "V", "supported_parameters": {"aspect_ratio": {"values": ["1:1"]}, "output_format": {"values": ["svg"]}}},
                {"id": "a/k3-edit", "name": "E", "supported_parameters": {"aspect_ratio": {"values": ["1:1"]}}},
                {"id": "a/remove-background", "name": "R", "supported_parameters": {}}]},
            "https://openrouter.ai/api/v1/images": {"data": [{"b64_json": b64(png(9, 9))}], "usage": {"cost": 0.04}},
        }
        answers = dict(answers)

        def ask(self, method, url, headers=None, json=None, **kw):
            assert kw["allow_redirects"] is False  # a key must never follow a redirect
            self.calls.append((method, url, headers, json))
            answer = self.answers.get(url, Reply({"error": {"message": "no"}}, 404))
            if isinstance(answer, Exception):
                raise answer
            return answer if isinstance(answer, Reply) else Reply(answer)

        def made(self):
            return [c for c in self.calls if c[0] == "POST"]
    c = Company()
    c.calls = []
    monkeypatch.setattr(etsy_ai.requests, "request", c.ask)
    return c


def connect(web, provider="openai", **more):
    return web.post("/api/ai/connect", {"provider": provider, "key": KEY, **more})


def make(web, provider="openai", model="gpt-image-2.5-flare", expect=200, wait=True, **more):
    out = web.post("/api/ai/make", {"provider": provider, "model": model, "shape": "2:3", "size": "1K", "prompt": "a leopard", "count": 1, **more}, expect)
    if expect != 200 or not wait:
        return out
    for _ in range(200):
        now = web.get("/api/ai")
        if not any(r["status"] == "making" for r in now["runs"]):
            return now
        time.sleep(0.02)
    raise AssertionError("still making")


def account(web, provider):
    return next(p for p in web.get("/api/ai")["providers"] if p["id"] == provider)


def test_the_key_is_kept_private(web, company):  # noqa: F811
    connect(web)
    assert KEY not in json.dumps(web.get("/api/ai"))
    path = os.path.join(eb.HERE, "ai.json")
    assert KEY in open(path).read() and (os.name == "nt" or stat.S_IMODE(os.stat(path).st_mode) == 0o600)
    web.post("/api/ai/disconnect", {"provider": "openai"})
    assert KEY not in open(path).read() and not account(web, "openai")["connected"]


def test_only_ais_that_make_pictures_are_offered(web, company):  # noqa: F811
    for p in ("openai", "gemini", "openrouter"):
        connect(web, p)
    ids = lambda p: [m["id"] for m in account(web, p)["models"]]
    assert ids("openai") == ["gpt-image-2.5-flare", "gpt-image-1.5"]
    assert ids("gemini") == ["gemini-nano-banana-3", "gemini-3.1-flash-lite-image"]
    assert ids("openrouter") == ["a/big", "a/plain"]
    assert account(web, "openrouter")["models"][0]["shapes"] == ["1:1", "2:3"]
    assert account(web, "openrouter")["models"][0]["sizes"] == ["1K", "4K"]


def test_a_refused_key_isnt_saved_or_repeated(web, company):  # noqa: F811
    company.answers["https://api.openai.com/v1/models"] = Reply({"error": {"message": f"Incorrect API key provided: {KEY}", "code": "invalid_api_key"}}, 401)
    error = web.post("/api/ai/connect", {"provider": "openai", "key": KEY}, 400)["error"]
    assert "didn't accept your key" in error and KEY not in error
    assert not os.path.exists(os.path.join(eb.HERE, "ai.json"))
    company.answers["https://generativelanguage.googleapis.com/v1beta/models?pageSize=1000"] = Reply(
        {"error": {"code": 400, "message": "API key not valid.", "details": [{"reason": "API_KEY_INVALID"}]}}, 400)
    assert "didn't accept your key" in web.post("/api/ai/connect", {"provider": "gemini", "key": KEY}, 400)["error"]


def test_each_company_is_asked_in_its_own_way(web, company):  # noqa: F811
    for p in ("openai", "gemini", "openrouter"):
        connect(web, p)
    make(web)
    make(web, "gemini", "gemini-nano-banana-3", shape="3:4", size="2K")
    make(web, "openrouter", "a/big", size="4K")
    now = make(web, "openrouter", "a/plain", shape="1:1")
    sent = [c[3] for c in company.made()]
    assert sent[0] == {"model": "gpt-image-2.5-flare", "prompt": "a leopard", "n": 1, "size": "1024x1536"}
    assert sent[1]["store"] is False and sent[1]["response_format"] == {"type": "image", "mime_type": "image/jpeg", "aspect_ratio": "3:4", "image_size": "2K"}
    assert sent[2] == {"model": "a/big", "prompt": "a leopard", "aspect_ratio": "2:3", "resolution": "4K"}
    assert "resolution" not in sent[3]
    assert company.made()[0][2] == {"Authorization": f"Bearer {KEY}"} and company.made()[1][2]["x-goog-api-key"] == KEY
    gemini = next(p for p in now["pictures"] if p["provider"] == "gemini")
    assert (gemini["width"], gemini["height"], gemini["ext"]) == (1752, 2336, "jpg")  # not its rough "thought"
    assert next(p for p in now["pictures"] if p["model"] == "a/big")["cost"] == 0.04


@pytest.mark.parametrize("shape", etsy_ai.SHAPES)
@pytest.mark.parametrize("size", ["1K", "2K", "4K"])
def test_openai_sizes_follow_its_rules(shape, size):
    w, h = map(int, etsy_ai.pixels(shape, size).split("x"))
    a, b = map(int, shape.split(":"))
    assert w % 16 == h % 16 == 0 and w * b == h * a and max(w, h) <= 3840 and w * h <= 3840 * 2160


def test_saving_moves_the_picture_to_the_library(web, company):  # noqa: F811
    connect(web)
    picture = make(web)["pictures"][0]
    assert raw(web, "GET", "/studio/" + picture["id"])[2] == png(1024, 1536)
    item = web.post("/api/ai/keep", {"id": picture["id"], "name": ""})["item"]
    assert (item["name"], item["width"], item["made_with"], item["prompt"]) == (
        "a leopard.png", 1024, "OpenAI: GPT Image 2.5 flare", "a leopard")
    assert raw(web, "GET", f"/library/{item['id']}/file")[2] == png(1024, 1536)
    assert web.get("/api/ai")["pictures"] == [] and raw(web, "GET", "/studio/" + picture["id"])[0] == 404
    web.post("/api/ai/keep", {"id": picture["id"]}, 400)  # a second press doesn't make a second copy
    assert len(web.get("/api/library")["items"]) == 1


def test_unsaved_pictures_survive_a_restart_and_can_be_thrown_away(web, company):  # noqa: F811
    connect(web)
    made = make(web, count=3)["pictures"]
    again = etsy_ai.Studio(None)
    assert len(again.status()["pictures"]) == 3
    left = web.post("/api/ai/discard", {"ids": [made[0]["id"]]})["pictures"]
    assert len(left) == 2 and not os.path.exists(os.path.join(eb.HERE, "studio", made[0]["id"] + ".png"))


@pytest.mark.parametrize("answer, says", [
    (Reply({"error": {"message": "x", "code": "moderation_blocked"}}, 400), "content rules"),
    (Reply({"error": {"message": "x", "code": "insufficient_quota"}}, 429), "run out of credit"),
    (Reply({"error": {"message": "slow down"}}, 429), "reached a limit"),
    (Reply(b"<html>oops", 502), "having trouble"),
    (Reply({"data": [{"b64_json": b64(b"<script>")}]}), "wasn't a picture"),
    (Reply({"data": []}), "didn't send a picture"),
    (etsy_ai.requests.ConnectionError(), "Couldn't reach"),
    (etsy_ai.requests.Timeout(), "in case it charged you"),
])
def test_problems_are_explained_and_never_retried(web, company, answer, says):  # noqa: F811
    connect(web)
    company.answers["https://api.openai.com/v1/images/generations"] = answer
    now = make(web)
    assert now["pictures"] == [] and says in now["runs"][0]["error"]
    assert len(company.made()) == 1  # trying again by itself could charge twice
    assert web.post("/api/ai/discard", {"ids": [now["runs"][0]["id"]]})["runs"] == []


def test_bad_requests_are_refused_before_costing_anything(web, company):  # noqa: F811
    make(web, expect=400)  # not connected
    connect(web)
    for bad in ({"prompt": " "}, {"prompt": "x" * 4001}, {"count": 5}, {"count": True}, {"model": "gpt-5.5"}, {"shape": "9:1"}, {"size": "8K"}):
        make(web, expect=400, **bad)
    assert company.made() == []


def test_any_other_ai_that_works_like_openais(web, company):  # noqa: F811
    web.post("/api/ai/connect", {"provider": "custom", "key": KEY, "url": "http://ai.example.com/v1", "model": "m"}, 400)  # key sent in the open
    web.post("/api/ai/connect", {"provider": "custom", "key": KEY, "url": "file:///etc/passwd", "model": "m"}, 400)
    company.answers["http://localhost:1234/v1/images/generations"] = {"data": [{"b64_json": b64(png(4, 4))}]}
    connect(web, "custom", url="http://localhost:1234/v1/images/generations", model="my-model")  # it has no list of models: fine
    assert account(web, "custom")["url"] == "http://localhost:1234/v1"
    assert len(make(web, "custom", "my-model")["pictures"]) == 1
    # pointing it somewhere new never sends the old key there
    company.calls.clear()
    web.post("/api/ai/connect", {"provider": "custom", "url": "https://elsewhere.example/v1", "model": "m"})
    assert company.calls[0][2] == {}


def test_a_shared_website_never_takes_a_key(hosted, company):  # noqa: F811
    app, _ = hosted
    with pytest.raises(etsy_ai.AIProblem, match="shares one password"):
        app.studio.connect({"provider": "openai", "key": KEY})
    assert company.calls == [] and app.studio.status()["can_connect"] is False


def test_pictures_need_a_log_on(hosted):  # noqa: F811
    _, visitor = hosted
    assert visitor().request("GET", "/studio/abc", token=False)[0] == 303
    assert visitor().request("GET", "/api/ai")[0] == 401


def test_practice_ai_works_without_an_account(shop, monkeypatch):
    monkeypatch.setattr(etsy_ai.time, "sleep", lambda s: None)
    data, ext = etsy_ai.Practice().make(None, "x", "2:3", "1K")[0]
    assert ext == "png" and data[16:24] == png(1024, 1536)[16:24]
    assert [p["id"] for p in etsy_ai.Studio(None, hosted=True, demo=True).status()["providers"] if p["connected"]] == ["practice"]
    assert not any(p["connected"] for p in etsy_ai.Studio(None).status()["providers"])


def test_improving_a_description_makes_nothing(web, company):  # noqa: F811
    web.post("/api/ai/improve", {"provider": "claude", "prompt": "a leopard"}, 400)  # not connected
    connect(web, "claude")
    assert company.made() == []  # checking the key is free
    web.post("/api/ai/improve", {"provider": "claude", "prompt": " "}, 400)
    assert web.post("/api/ai/improve", {"provider": "claude", "prompt": "a leopard", "shape": "3:4"}) == {"prompt": "A bold leopard at dusk."}
    _, url, headers, body = company.made()[0]
    assert url == "https://api.anthropic.com/v1/messages" and headers["x-api-key"] == KEY
    assert body["model"] == "claude-opus-5-5" and "a leopard" in body["messages"][0]["content"] and "3:4" in body["messages"][0]["content"]
    assert web.get("/api/ai")["pictures"] == []
    make(web, "claude", "claude-opus-5-5", expect=400)  # it can't make pictures


@pytest.mark.parametrize("answer, says", [
    ({"stop_reason": "refusal", "content": []}, "won't help"),
    ({"stop_reason": "max_tokens", "content": [{"type": "text", "text": "A bo"}]}, "stopped before"),
    (Reply({"type": "error", "error": {"type": "invalid_request_error", "message": "Your credit balance is too low"}}, 400), "run out of credit"),
    (Reply({"type": "error", "error": {"type": "authentication_error", "message": "invalid x-api-key"}}, 401), "didn't accept your key"),
    (Reply({"type": "error", "error": {"type": "overloaded_error", "message": "Overloaded"}}, 529), "having trouble"),
])
def test_claudes_problems_are_explained(web, company, answer, says):  # noqa: F811
    connect(web, "claude")
    company.answers["https://api.anthropic.com/v1/messages"] = answer
    assert says in web.post("/api/ai/improve", {"provider": "claude", "prompt": "a leopard"}, 400)["error"]
    assert len(company.made()) == 1


def write(web, provider="claude", expect=200, **more):
    return make(web, provider, expect=expect, kind="text", text_kind="quote", **more)


def test_text_can_be_made_changed_and_saved(web, company):  # noqa: F811
    connect(web, "claude")
    company.answers["https://api.anthropic.com/v1/messages"] = {"stop_reason": "end_turn", "content": [{"type": "text", "text": "Grow slow\n---\nStay wild\n\n---\n"}]}
    made = write(web, count=2)["pictures"]
    assert sorted(p["text"] for p in made) == ["Grow slow", "Stay wild"] and len(company.made()) == 1  # one request, so one charge
    assert "2 different versions" in company.made()[0][3]["system"] and "wall art" in company.made()[0][3]["system"]
    item = web.post("/api/ai/keep", {"id": made[0]["id"], "name": "Saying", "text": "My caf\u00e9 version"})["item"]
    assert (item["name"], item["kind"], item["made_with"], item["prompt"]) == ("Saying.txt", "text", "Claude", "a leopard")
    assert raw(web, "GET", f"/library/{item['id']}/file")[2].decode() == "My caf\u00e9 version"
    web.post("/api/ai/keep", {"id": made[1]["id"], "text": "  "}, 400)
    assert [p["id"] for p in web.get("/api/ai")["pictures"]] == [made[1]["id"]]  # emptying it by mistake loses nothing


@pytest.mark.parametrize("provider, says", [("openai", "One"), ("openrouter", "Two"), ("gemini", "Here"), ("claude", "A bold leopard at dusk.")])
def test_each_ai_can_write(web, company, provider, says):  # noqa: F811
    connect(web, provider)
    assert [p["text"] for p in write(web, provider)["pictures"]] == [says]
    assert "a leopard" in json.dumps(company.made()[0][3]) and "wall art" in json.dumps(company.made()[0][3])


def test_text_requests_are_checked_first(web, company):  # noqa: F811
    write(web, expect=400)  # not connected
    connect(web, "claude")
    for bad in ({"prompt": ""}, {"count": 9}, {"text_kind": "virus"}):
        make(web, "claude", expect=400, **{"kind": "text", "text_kind": "quote", **bad})
    web.post("/api/ai/connect", {"provider": "custom", "url": "http://localhost:1/v1", "model": "m"}, 200)
    write(web, "custom", expect=400)  # that one only makes pictures
    assert company.made() == []
    company.answers["https://api.anthropic.com/v1/messages"] = {"stop_reason": "end_turn", "content": []}
    assert "didn't send any words" in write(web)["runs"][0]["error"]


def test_companies_that_keep_copies_are_asked_not_to(web, company):  # noqa: F811
    for p in ("openai", "gemini"):  # the privacy policy says so
        connect(web, p)
        write(web, p)
    assert [c[3]["store"] for c in company.made()] == [False, False]


def test_a_picture_can_be_the_starting_point(web, company):  # noqa: F811
    for p in ("openai", "gemini", "openrouter"):
        connect(web, p)
    start = {"name": "Leopard print.png", "data": b64(png(40, 60))}
    assert [m["changes"] for m in account(web, "openrouter")["models"]] == [False, True]
    make(web, start=start)
    make(web, "gemini", "gemini-nano-banana-3", start=start)
    now = make(web, "openrouter", "a/plain", shape="1:1", start=start)
    openai, gemini, router = company.made()
    assert openai[1].endswith("/images/edits") and openai[3]["images"] == [{"image_url": "data:image/png;base64," + start["data"]}]
    assert gemini[3]["input"][1] == {"type": "image", "mime_type": "image/png", "data": start["data"]}
    assert router[3]["input_references"] == [{"type": "image_url", "image_url": {"url": "data:image/png;base64," + start["data"]}}]
    assert {p["made_from"] for p in now["pictures"]} == {"Leopard print.png"}
    item = web.post("/api/ai/keep", {"id": now["pictures"][0]["id"]})["item"]
    assert item["made_from"] == "Leopard print.png"


def test_a_starting_picture_is_checked_before_anything_is_sent(web, company):  # noqa: F811
    connect(web, "openrouter")
    connect(web, "custom", url="https://ai.example.com/v1", model="my-model")
    good = {"name": "x.png", "data": b64(png(4, 4))}
    assert "can't start from a picture" in make(web, "openrouter", "a/big", expect=400, start=good)["error"]
    assert "can't start from a picture" in make(web, "custom", "my-model", expect=400, start=good)["error"]
    assert "didn't arrive properly" in make(web, "openrouter", "a/plain", shape="1:1", expect=400, start={"data": "not a picture!"})["error"]
    assert "wasn't a picture" in make(web, "openrouter", "a/plain", shape="1:1", expect=400, start={"data": b64(b"GIF89a....")})["error"]
    assert not company.made()


def test_older_openai_and_google_connections_can_change_pictures(web, company):  # noqa: F811
    connect(web)
    saved = json.load(open(os.path.join(eb.HERE, "ai.json")))
    for m in saved["openai"]["models"]:
        del m["changes"]
    json.dump(saved, open(os.path.join(eb.HERE, "ai.json"), "w"))
    assert all(m["changes"] for m in account(web, "openai")["models"])
