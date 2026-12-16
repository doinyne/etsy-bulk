"""The Library: files go in and come out unchanged, and stay private."""
import base64
import http.client
import json
import os
import struct
import zlib
from urllib.parse import quote, urlparse

import pytest

import etsy_bulk as eb
import etsy_library as library
from test_web import web  # noqa: F401  (fixture)
from test_web_login import hosted  # noqa: F401  (fixture)


def png(w, h):
    def chunk(kind, body):
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 0, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(b"\0" * (w + 1) * h)) + chunk(b"IEND", b""))


def jpeg(w, h):
    return (b"\xff\xd8\xff\xe0" + struct.pack(">H", 16) + b"JFIF\0" + b"\0" * 9 +
            b"\xff\xc2" + struct.pack(">HBHHB", 11, 8, h, w, 1) + b"\1\x11\0" + b"\xff\xd9")


def tiff(w, h, end="<"):
    entry = lambda tag, n: struct.pack(end + "HHII", tag, 4, 1, n)
    return (b"II*\0" if end == "<" else b"MM\0*") + struct.pack(end + "IH", 8, 2) + entry(256, w) + entry(257, h) + b"\0" * 4


def raw(web, method, path, data=None, token=True, length=None):
    conn = http.client.HTTPConnection("127.0.0.1", urlparse(web.url).port, timeout=10)
    headers = {"X-Token": web.token} if token else {}
    if length is not None:
        headers["Content-Length"] = str(length)
    conn.request(method, path, body=data, headers=headers)
    if length is not None:
        conn.sock.shutdown(1)  # hang up part way
    r = conn.getresponse()
    out = r.status, r.headers, r.read()
    conn.close()
    return out


def add(web, name, data, expect=200):
    status, _, body = raw(web, "POST", "/api/library/add?name=" + quote(name), data)
    assert status == expect, (status, body)
    return json.loads(body).get("item") if expect == 200 else json.loads(body)["error"]


def names(web):
    return sorted(i["name"] for i in web.get("/api/library")["items"])


def test_a_file_comes_back_exactly_as_it_went_in(web):  # noqa: F811
    data = os.urandom(700_000)  # several chunks
    item = add(web, "Snow Leopard – Café.psd", data)
    assert item["kind"] == "design" and item["size"] == len(data)
    status, headers, body = raw(web, "GET", f"/library/{item['id']}/file", token=False)
    assert status == 200 and body == data
    assert headers["Content-Disposition"].startswith("attachment") and quote("Café") in headers["Content-Disposition"]


@pytest.mark.parametrize("name, data", [
    ("a.png", png(40, 30)), ("a.jpg", jpeg(40, 30)), ("a.tif", tiff(40, 30)), ("b.tiff", tiff(40, 30, ">")),
    ("a.gif", b"GIF89a" + struct.pack("<HH", 40, 30) + b"\0" * 20),
    ("a.psd", b"8BPS\0\1" + b"\0" * 6 + b"\0\3" + struct.pack(">II", 30, 40) + b"\0" * 10),
])
def test_picture_sizes_are_read(web, name, data):  # noqa: F811
    item = add(web, name, data)
    assert (item["width"], item["height"]) == (40, 30)


def test_a_broken_picture_is_still_kept(web):  # noqa: F811
    for name, data in (("x.jpg", b"\xff\xd8\xff"), ("y.tif", b"II*\0\xff\xff\xff\x7f"), ("z.png", b"not a png")):
        assert "width" not in add(web, name, data)
    assert names(web) == ["x.jpg", "y.tif", "z.png"]


def test_two_files_with_one_name_are_both_kept(web):  # noqa: F811
    add(web, "fox.png", png(1, 1)), add(web, "FOX.png", png(2, 2))
    assert names(web) == ["FOX (2).png", "fox.png"]


def test_files_it_cannot_keep_are_refused(web, monkeypatch):  # noqa: F811
    assert "can't keep .exe" in add(web, "bad.exe", b"MZ", expect=400)
    assert "can't keep .html" in add(web, "page.html", b"<script>", expect=400)
    assert "empty" in add(web, "nothing.png", b"", expect=400)
    monkeypatch.setattr(library, "MAX_FILE", 100)
    assert "too big" in add(web, "huge.png", b"x" * 101, expect=413)
    assert names(web) == []


def test_names_cannot_escape_the_library_folder(web):  # noqa: F811
    item = add(web, "../../../config.txt", b"hello")
    assert item["name"] == "config.txt"
    assert os.listdir(os.path.join(eb.HERE, "library", "files")) == [item["id"] + ".txt"]
    for path in ("/library/../config.json/file", "/library/%2e%2e%2fconfig/file", f"/library/{item['id']}/../../x"):
        assert raw(web, "GET", path)[0] == 404


def test_half_a_file_is_not_kept(web):  # noqa: F811
    status, _, body = raw(web, "POST", "/api/library/add?name=cut.png", b"x" * 10, length=5000)
    assert status == 400 and b"didn't arrive in full" in body
    assert names(web) == [] and os.listdir(os.path.join(eb.HERE, "library", "files")) == []


def test_an_svg_cannot_run_scripts(web):  # noqa: F811
    item = add(web, "logo.svg", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>")
    _, headers, _ = raw(web, "GET", f"/library/{item['id']}/file")
    assert headers["Content-Security-Policy"].startswith("sandbox; default-src 'none'")
    assert headers["X-Content-Type-Options"] == "nosniff"


def test_texts_can_be_written_and_changed(web):  # noqa: F811
    item = web.post("/api/library/text", {"name": "Quote", "text": "Be wild"})["item"]
    assert item["name"] == "Quote.txt" and item["start"] == "Be wild"
    web.post("/api/library/text", {"id": item["id"], "text": "Stay wild – always"})
    assert raw(web, "GET", f"/library/{item['id']}/file")[2].decode() == "Stay wild – always"
    assert web.post("/api/library/text", {"text": "No name given"})["item"]["name"] == "No name given.txt"
    web.post("/api/library/text", {"text": "  "}, expect=400)
    art = add(web, "a.png", png(1, 1))
    web.post("/api/library/text", {"id": art["id"], "text": "oops"}, expect=400)


def test_rename_keeps_the_type(web):  # noqa: F811
    item = add(web, "a.png", png(1, 1))
    assert web.post("/api/library/rename", {"id": item["id"], "name": "Fox.PNG"})["item"]["name"] == "Fox.png"
    assert web.post("/api/library/rename", {"id": item["id"], "name": "page.html"})["item"]["name"] == "page.html.png"
    web.post("/api/library/rename", {"id": item["id"], "name": " "}, expect=400)
    web.post("/api/library/rename", {"id": item["id"], "name": "..."}, expect=400)


def test_delete_removes_the_file_and_its_preview(web):  # noqa: F811
    keep, go = add(web, "keep.png", png(1, 1)), add(web, "go.png", png(1, 1))
    assert raw(web, "POST", f"/api/library/preview?id={go['id']}", png(5, 5))[0] == 200
    assert raw(web, "GET", f"/library/{go['id']}/preview")[1]["Content-Type"] == "image/png"
    assert web.post("/api/library/delete", {"ids": [go["id"], "unknown"]}) == {"deleted": 1}
    assert names(web) == ["keep.png"]
    assert os.listdir(os.path.join(eb.HERE, "library", "files")) == [keep["id"] + ".png"]
    assert os.listdir(os.path.join(eb.HERE, "library", "previews")) == []


def test_previews_must_be_pictures(web):  # noqa: F811
    item = add(web, "a.png", png(1, 1))
    assert raw(web, "POST", f"/api/library/preview?id={item['id']}", b"<html>")[0] == 400


def test_a_damaged_list_is_never_replaced_by_an_empty_one(web):  # noqa: F811
    add(web, "a.png", png(1, 1))
    path = os.path.join(eb.HERE, "library", "library.json")
    with open(path, "w") as f:
        f.write("{oops")
    assert "can't be read" in add(web, "b.png", png(1, 1), expect=400)
    with open(path) as f:
        assert f.read() == "{oops"


def test_other_pages_cannot_add_or_list(web):  # noqa: F811
    assert raw(web, "POST", "/api/library/add?name=a.png", b"x", token=False)[0] == 403
    assert raw(web, "GET", "/api/library", token=False)[0] == 403


def test_on_a_server_only_people_logged_on_can_see_files(hosted, monkeypatch):  # noqa: F811
    app, visitor = hosted
    sent = [b"secret art"]
    item = app.library.add("a.txt", 10, lambda n: app.library._take(sent, n))["item"]
    stranger, owner = visitor(), visitor()
    for path in (f"/library/{item['id']}/file", f"/library/{item['id']}/preview"):
        assert stranger.request("GET", path, token=False)[0] == 303
    assert stranger.request("GET", "/api/library")[0] == 401
    assert stranger.request("POST", "/api/library/add?name=a.png", body={})[0] == 401
    owner.log_in()
    assert owner.request("GET", f"/library/{item['id']}/file", token=False)[2] == b"secret art"
    monkeypatch.setattr(library, "HOSTED_LIMIT", 12)
    with pytest.raises(library.TooBig, match="full"):
        app.library.check("b.txt", 5)


def test_a_library_picture_can_be_a_new_listings_photo(web):  # noqa: F811
    web.run_job("/api/refresh", {})
    picture = png(40, 60)
    item = add(web, "Fox.png", picture)
    data = raw(web, "GET", f"/library/{item['id']}/file")[2]  # what the browser does when it's chosen
    path = web.post("/api/upload", {"name": item["name"], "data": base64.b64encode(data).decode()})["path"]
    new = {"template_listing_id": web.shop.ids("leopard"), "title": "Fox Print", "description": "A fox.",
           "tags": ["fox"], "section": "", "images": [path]}
    [made] = web.run_job("/api/create", {"items": [new]})["result"]["created"]
    [photo] = web.shop.fake.images[int(made["listing_id"])]
    assert (photo["filename"], photo["size"]) == ("Fox.png", len(picture))
    assert names(web) == ["Fox.png"]  # still in the Library
