#!/usr/bin/env python3
"""
Try the tool against a pretend shop: no Etsy account needed.

    python tests/demo_shop.py export        # then open demo/listings.csv in Excel
    python tests/demo_shop.py apply         # any etsy_bulk.py command works
    python tests/demo_shop.py apply --go
    python tests/demo_shop.py reset         # start again with a fresh shop
    python etsy_web.py --demo               # the desktop interface, on the same pretend shop

Everything lives in the demo/ folder: the spreadsheets, backups and logs the tool
makes, plus demo/fake_shop.json, which is the pretend shop itself (447 listings,
like TheLeopardsPrints). Changes you "send to Etsy" are saved there, so the next
export shows them.
"""
import json
import os
import shutil
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)

import etsy_bulk as eb  # noqa: E402
from fake_etsy import KEYSTRING, SHARED_SECRET, FakeEtsy  # noqa: E402

DEMO = os.path.join(ROOT, "demo")


def use_pretend_shop(folder=DEMO, sign_in=True):
    """Point etsy_bulk at a pretend 447-listing shop kept in `folder`.
    Returns (fake, save): call save() to keep the pretend shop's changes."""
    os.makedirs(folder, exist_ok=True)
    state = os.path.join(folder, "fake_shop.json")
    if os.path.exists(state):
        fake = FakeEtsy.load(state)
    else:
        fake = FakeEtsy()
        fake.seed_sample_shop(extra=437)
        print("Made a pretend shop with 447 listings in demo/fake_shop.json.\n")
    eb.set_workdir(folder)
    with open(eb.CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump({"keystring": KEYSTRING, "shared_secret": SHARED_SECRET}, f)
    if sign_in:
        eb.save_tokens(fake.new_tokens())
    eb.requests.Session = lambda: fake
    eb.requests.post = fake.token_post
    eb.webbrowser.open = fake.approve_in_browser
    eb.pause = lambda seconds: None  # no need to be gentle with a pretend shop

    def save():
        fake.save(state)
    save()
    return fake, save


def main():
    if sys.argv[1:2] == ["reset"]:
        shutil.rmtree(DEMO, ignore_errors=True)
        print("Removed the demo folder. The next command starts a fresh pretend shop.")
        return
    fake, save = use_pretend_shop(sign_in=sys.argv[1:2] != ["auth"])
    try:
        eb.main()
    finally:
        save()


if __name__ == "__main__":
    main()
