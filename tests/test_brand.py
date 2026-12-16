"""The name and logo: the same everywhere, and visible before logging on."""
import importlib.util
import os

from test_web_login import hosted  # noqa: F401  (a server with a password)

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def brand():
    spec = importlib.util.spec_from_file_location("brand", os.path.join(ROOT, "tools", "brand.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_logo_files_match_the_drawing():
    b = brand()
    assert len(b.FLASK) == 16 and {len(r) for r in b.FLASK} == {16}
    for name, data in b.files().items():
        if name.endswith(".png"):
            continue  # compressed bytes can differ between zlib versions
        with open(os.path.join(ROOT, "web", name), "rb") as f:
            assert f.read() == data, f"web/{name} is out of date: run python tools/brand.py"


def test_old_name_is_gone_from_what_people_see():
    for name in ("apps.js", "os.js", "shop.js", "review.js", "wizard.js", "index.html", "privacy.html"):
        with open(os.path.join(ROOT, "web", name), encoding="utf-8") as f:
            assert "LeopardOS" not in f.read(), name


def test_the_logo_shows_before_logging_on_but_the_app_does_not(hosted):  # noqa: F811
    _, visitor = hosted
    v = visitor()
    for path, kind in (("/logo.svg", "image/svg+xml"), ("/wordmark.svg", "image/svg+xml"),
                       ("/apple-touch-icon.png", "image/png")):
        status, headers, _ = v.request("GET", path, token=False)
        assert status == 200 and headers["Content-Type"].startswith(kind), path
    for path in ("/brand.js", "/apps.js", "/index.html"):
        assert v.request("GET", path, token=False)[0] == 303, path
