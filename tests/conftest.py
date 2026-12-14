"""Test setup: every test gets its own folder and its own pretend Etsy shop."""
import json
import os
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))  # so `import etsy_bulk` works
sys.path.insert(0, HERE)

import etsy_bulk as eb  # noqa: E402
from fake_etsy import KEYSTRING, SHARED_SECRET, FakeEtsy  # noqa: E402


class Result:
    def __init__(self, code, out):
        self.code, self.out = code, out

    def __repr__(self):
        return f"<exit {self.code}>\n{self.out}"


class Shop:
    """The test's view of things: the fake Etsy, the tool's folder, and run()."""

    def __init__(self, fake, folder, monkeypatch, capsys):
        self.fake, self.dir = fake, folder
        self._mp, self._capsys = monkeypatch, capsys
        self.sleeps = []

    # -- running the tool --------------------------------------------------
    def run(self, *argv, typed=None):
        """Run `python etsy_bulk.py <argv>`. typed: what the user types at a prompt."""
        self._mp.setattr(sys, "argv", ["etsy_bulk.py", *argv])
        if isinstance(typed, list):  # several answers, one per prompt
            answers = list(typed)

            def scripted(prompt=""):
                print(prompt)
                if not answers:
                    raise AssertionError(f"the tool asked for more input than scripted: {prompt!r}")
                return answers.pop(0)
            self._mp.setattr("builtins.input", scripted)
        elif typed is not None:
            self._mp.setattr("builtins.input", lambda prompt="": typed)
        else:
            def no_input(prompt=""):
                raise AssertionError(f"the tool asked for input unexpectedly: {prompt!r}")
            self._mp.setattr("builtins.input", no_input)
        code = 0
        try:
            eb.main()
        except SystemExit as e:
            code = e.code
        cap = self._capsys.readouterr()
        out = cap.out + cap.err
        if isinstance(code, str):  # sys.exit("message") prints the message
            out, code = out + code + "\n", 1
        return Result(code or 0, out)

    # -- files ---------------------------------------------------------------
    def path(self, name):
        return os.path.join(self.dir, name)

    def read_csv(self, name):
        return eb.read_csv(self.path(name))

    def write_csv(self, name, rows, cols=None):
        cols = cols or (list(rows[0]) if rows else ["listing_id"])
        eb.write_csv(self.path(name), cols, rows)

    def edit_listing(self, listing_id, **changes):
        rows = self.read_csv("listings.csv")
        row = next(r for r in rows if r["listing_id"] == str(listing_id))
        row.update({k: str(v) for k, v in changes.items()})
        self.write_csv("listings.csv", rows, eb.LISTING_COLS)

    def edit_variation(self, listing_id, variation, /, **changes):
        rows = self.read_csv("variations.csv")
        row = next(r for r in rows
                   if r["listing_id"] == str(listing_id) and r["variation"] == variation)
        row.update({k: str(v) for k, v in changes.items()})
        self.write_csv("variations.csv", rows, eb.VARIATION_COLS)

    def logs(self, prefix):
        folder = self.path("logs")
        names = sorted(n for n in os.listdir(folder) if n.startswith(prefix)) if os.path.isdir(folder) else []
        return [row for n in names for row in eb.read_csv(os.path.join(folder, n))]

    def ids(self, name):
        return self.fake.ids[name]


@pytest.fixture
def shop(tmp_path, monkeypatch, capsys):
    """A fresh sample shop (10 listings covering every case) and an empty tool folder,
    already set up and signed in."""
    fake = FakeEtsy()
    fake.seed_sample_shop()
    return make_shop(fake, tmp_path, monkeypatch, capsys)


def make_shop(fake, folder, monkeypatch, capsys, signed_in=True):
    """Point the tool at `folder`, give it a config, and wire it to `fake`."""
    eb.set_workdir(folder)  # undone after each test by _restore_workdir
    s = Shop(fake, str(folder), monkeypatch, capsys)
    with open(s.path("config.json"), "w", encoding="utf-8") as f:
        json.dump({"keystring": KEYSTRING, "shared_secret": SHARED_SECRET}, f)
    if signed_in:
        eb.save_tokens(fake.new_tokens())
    monkeypatch.setattr(eb.requests, "Session", lambda: fake)
    monkeypatch.setattr(eb.requests, "post", fake.token_post)
    monkeypatch.setattr(eb.webbrowser, "open", fake.approve_in_browser)
    monkeypatch.setattr(eb, "pause", s.sleeps.append)  # record waits instead of waiting
    monkeypatch.chdir(folder)
    return s


@pytest.fixture(autouse=True)
def _restore_workdir():
    original = eb.HERE
    yield
    eb.set_workdir(original)
    eb.MENU_MODE = False
