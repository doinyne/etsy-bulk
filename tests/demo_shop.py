#!/usr/bin/env python3
"""
Try the tool against a pretend shop: no Etsy account needed.

    python tests/demo_shop.py export        # then open demo/listings.csv in Excel
    python tests/demo_shop.py apply         # any etsy_bulk.py command works
    python tests/demo_shop.py apply --go
    python tests/demo_shop.py reset         # start again with a fresh shop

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
STATE = os.path.join(DEMO, "fake_shop.json")


def main():
    if sys.argv[1:2] == ["reset"]:
        shutil.rmtree(DEMO, ignore_errors=True)
        print("Removed the demo folder. The next command starts a fresh pretend shop.")
        return
    os.makedirs(DEMO, exist_ok=True)
    if os.path.exists(STATE):
        fake = FakeEtsy.load(STATE)
    else:
        fake = FakeEtsy()
        fake.seed_sample_shop(extra=437)
        print("Made a pretend shop with 447 listings in demo/fake_shop.json.\n")

    eb.set_workdir(DEMO)
    with open(eb.CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump({"keystring": KEYSTRING, "shared_secret": SHARED_SECRET}, f)
    if not os.path.exists(eb.TOKEN_FILE) or sys.argv[1:2] != ["auth"]:
        eb.save_tokens(fake.new_tokens())
    eb.requests.Session = lambda: fake
    eb.requests.post = fake.token_post
    eb.webbrowser.open = fake.approve_in_browser
    eb.pause = lambda seconds: None  # no need to be gentle with a pretend shop
    try:
        eb.main()
    finally:
        fake.save(STATE)


if __name__ == "__main__":
    main()
