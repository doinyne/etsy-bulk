#!/usr/bin/env python3
"""
etsy_bulk.py - bulk edit and bulk create Etsy listings from spreadsheets.

Commands:
  python etsy_bulk.py auth      Sign in to Etsy once (opens your browser)
  python etsy_bulk.py export    Download every listing into listings.csv + variations.csv
  python etsy_bulk.py apply     Show what would change on Etsy (a dry run, nothing is sent)
  python etsy_bulk.py apply --go     Actually send those changes to Etsy
  python etsy_bulk.py create    Show which new listings would be made from new_listings.csv
  python etsy_bulk.py create --go    Actually create them (as drafts)
  python etsy_bulk.py delete    Show which listings in delete_listings.csv would be deleted
  python etsy_bulk.py delete --go    Permanently delete them (asks you to type a confirmation)
  python etsy_bulk.py           A simple numbered menu (what the packaged app shows)

See docs/guide.md for the full walkthrough.
"""
import argparse
import base64
import csv
import hashlib
import http.server
import json
import os
import re
import secrets
import sys
import threading
import time
import urllib.parse
import webbrowser
from datetime import datetime, timedelta

import requests

def set_workdir(path):
    """Point every file the tool reads and writes at one folder (tests use this too)."""
    global HERE, CONFIG_FILE, TOKEN_FILE, BACKUP_DIR, SNAPSHOT_FILE, LISTINGS_CSV
    global VARIATIONS_CSV, NEW_LISTINGS_CSV, DELETE_CSV, LOG_DIR, NEW_PHOTOS_FILE
    HERE = os.path.abspath(path)
    CONFIG_FILE = os.path.join(HERE, "config.json")
    TOKEN_FILE = os.path.join(HERE, "tokens.json")
    BACKUP_DIR = os.path.join(HERE, "backups")
    SNAPSHOT_FILE = os.path.join(BACKUP_DIR, "latest_export.json")
    LISTINGS_CSV = os.path.join(HERE, "listings.csv")
    VARIATIONS_CSV = os.path.join(HERE, "variations.csv")
    NEW_LISTINGS_CSV = os.path.join(HERE, "new_listings.csv")
    DELETE_CSV = os.path.join(HERE, "delete_listings.csv")
    LOG_DIR = os.path.join(HERE, "logs")
    NEW_PHOTOS_FILE = os.path.join(HERE, "new_photos.json")


set_workdir(os.path.dirname(os.path.abspath(__file__)))

API = "https://api.etsy.com/v3/application"
TOKEN_URL = "https://api.etsy.com/v3/public/oauth/token"
CONNECT_URL = "https://www.etsy.com/oauth/connect"
SCOPES = "listings_r listings_w shops_r"
PAUSE = 0.15  # seconds between calls; Etsy allows ~10 requests/second
MAX_AGE = 6 * 3600      # seconds: Etsy's terms don't allow showing listings older than this
REFRESH_AFTER = 5 * 3600  # fetch a fresh copy from here, so there's time before MAX_AGE
KEEP_BACKUPS_DAYS = 30
FILES_LOCK = threading.RLock()  # held while the downloaded shop and spreadsheets are replaced together
STATES = ["active", "draft", "inactive", "expired", "sold_out"]

# Listing fields you can edit in listings.csv (price/quantity/SKU live in variations.csv)
EDITABLE = ["title", "description", "tags", "materials", "section", "state",
            "should_auto_renew", "shipping_profile_id"]
LISTING_COLS = ["listing_id", "url", "state", "title", "description", "tags",
                "materials", "section", "should_auto_renew", "shipping_profile_id",
                "type", "taxonomy_id", "who_made", "when_made"]
VARIATION_COLS = ["listing_id", "listing_title", "variation", "sku", "price",
                  "quantity", "is_enabled"]
NEW_COLS = ["template_listing_id", "title", "description", "tags", "section",
            "images"]

# Plain-English names for fields, used when showing changes
LABELS = {"title": "title", "description": "description", "tags": "tags",
          "materials": "materials", "section": "section", "state": "state",
          "should_auto_renew": "auto-renew", "shipping_profile_id": "shipping profile",
          "price": "price", "quantity": "quantity", "sku": "SKU",
          "is_enabled": "available"}

# Inventory fields that Etsy only lets vary by the properties listed in these keys
ON_PROPERTY = {"price": "price_on_property", "quantity": "quantity_on_property",
               "sku": "sku_on_property"}


# How to do things, worded for command-line users and for the double-click menu
MENU_MODE = False
HINTS = {
    "auth": ("run  python etsy_bulk.py auth", "choose 1 (Sign in to Etsy) in the menu"),
    "export": ("run  python etsy_bulk.py export", "choose 2 (Download my shop) in the menu"),
    "keys": ("copy config.example.json to config.json and fill in your Etsy app keystring "
             "and shared secret", "choose 7 (Change my Etsy app keys) in the menu"),
}


def hint(what):
    return HINTS[what][MENU_MODE]


# ----------------------------------------------------------------------------
# Config and sign-in
# ----------------------------------------------------------------------------
def load_config():
    if not os.path.exists(CONFIG_FILE):
        sys.exit(f"Your Etsy app keys aren't set up yet. To set them up, {hint('keys')}.")
    with open(CONFIG_FILE, encoding="utf-8") as f:
        cfg = json.load(f)
    if not cfg.get("keystring") or "PASTE" in cfg.get("keystring", ""):
        sys.exit(f"Your Etsy app keys aren't set up yet. To set them up, {hint('keys')}.")
    cfg.setdefault("redirect_uri", "http://localhost:3003/oauth/redirect")
    return cfg


def api_key_header(cfg):
    # Etsy's docs ask for "keystring:shared_secret" in the x-api-key header.
    if cfg.get("shared_secret"):
        return f"{cfg['keystring']}:{cfg['shared_secret']}"
    return cfg["keystring"]


def save_tokens(tok):
    # The access token starts "<user_id>." on first sign-in. Remember the user id,
    # because Etsy's docs suggest refreshed tokens may not carry it.
    if "user_id" not in tok and "." in tok.get("access_token", ""):
        tok["user_id"] = tok["access_token"].split(".")[0]
    tok["expires_at"] = time.time() + int(tok.get("expires_in", 3600)) - 60
    with open(TOKEN_FILE, "w", encoding="utf-8") as f:
        json.dump(tok, f, indent=2)


def cmd_auth(args):
    cfg = load_config()
    redirect = cfg["redirect_uri"]
    parsed = urllib.parse.urlparse(redirect)
    verifier = secrets.token_urlsafe(64)[:96]
    challenge = base64.urlsafe_b64encode(
        hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    url = CONNECT_URL + "?" + urllib.parse.urlencode({
        "response_type": "code", "redirect_uri": redirect, "scope": SCOPES,
        "client_id": cfg["keystring"], "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256"})

    result = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if "code" in q or "error" in q:
                result.update({k: v[0] for k, v in q.items()})
                msg = "Signed in. You can close this tab and go back to the terminal."
                if "error" in q:
                    msg = "Etsy said: " + q.get("error_description", q["error"])[0]
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(f"<h2>{msg}</h2>".encode())
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, *a):
            pass

    server = http.server.HTTPServer((parsed.hostname, parsed.port or 80), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print("Opening Etsy in your browser. Approve access there.")
    print("If it doesn't open, paste this link into your browser:\n\n" + url + "\n")
    webbrowser.open(url)
    while not result:
        time.sleep(0.3)
    server.shutdown()

    if "error" in result:
        sys.exit("Sign-in failed: " + result.get("error_description", result["error"]))
    if result.get("state") != state:
        sys.exit("Sign-in failed: the reply didn't match this request. Try again.")
    r = requests.post(TOKEN_URL, data={
        "grant_type": "authorization_code", "client_id": cfg["keystring"],
        "redirect_uri": redirect, "code": result["code"],
        "code_verifier": verifier})
    if r.status_code != 200:
        sys.exit(f"Couldn't get a token from Etsy ({r.status_code}): {r.text}")
    save_tokens(r.json())
    print("Signed in. Your login is saved in tokens.json (keep that file private).")


# ----------------------------------------------------------------------------
# API client
# ----------------------------------------------------------------------------
class EtsyError(Exception):
    """A plain-English message for the user, plus the raw technical detail for the log."""

    def __init__(self, message, detail=""):
        super().__init__(message)
        self.detail = detail


def etsy_error(method, path, r):
    try:
        j = r.json()
        msg = j.get("error") or j.get("message") or r.text
    except ValueError:
        msg = r.text
    msg = " ".join(str(msg).split())[:300]
    what = {
        400: "Etsy didn't accept this",
        401: f"Etsy didn't accept your sign-in. To sign in again, {hint('auth')}",
        403: "Etsy says this app isn't allowed to do that (check your Etsy app is "
             "approved and you signed in with the shop owner's account)",
        404: "Etsy couldn't find it (it may have been deleted)",
        409: "Etsy said something else changed this at the same moment. Try again",
    }.get(r.status_code, f"Etsy returned an error (code {r.status_code})")
    return EtsyError(f"{what}. Etsy's message: {msg}" if msg else what,
                     detail=f"{method} {path} -> {r.status_code}: {r.text[:1000]}")


def log_detail(e):
    """What to write in the log's detail column for an error."""
    return f"{e} [{e.detail}]" if getattr(e, "detail", "") else str(e)


def progress(done, total):
    """Called as long jobs advance. The desktop interface replaces this to draw a
    progress bar; on the command line it does nothing."""


def pause(seconds):
    """Wait between API calls (tests swap this out so they don't really wait)."""
    time.sleep(seconds)


REFRESHING = threading.Lock()


class Etsy:
    def __init__(self, cfg):
        self.cfg = cfg
        if not os.path.exists(TOKEN_FILE):
            sys.exit(f"You're not signed in to Etsy yet. To sign in, {hint('auth')}.")
        with open(TOKEN_FILE, encoding="utf-8") as f:
            self.tok = json.load(f)
        self.s = requests.Session()
        self._shop_id = cfg.get("shop_id")
        self.shop_name = None

    def _refresh(self):
        with REFRESHING:  # the desktop can talk to Etsy from two places at once
            self._refresh_now()

    def _refresh_now(self):
        # A refresh token only works once: if someone else just refreshed, use theirs.
        with open(TOKEN_FILE, encoding="utf-8") as f:
            saved = json.load(f)
        if (saved.get("access_token") != self.tok.get("access_token")
                and time.time() < saved.get("expires_at", 0)):
            self.tok = saved
            return
        r = requests.post(TOKEN_URL, data={
            "grant_type": "refresh_token", "client_id": self.cfg["keystring"],
            "refresh_token": self.tok["refresh_token"]})
        if r.status_code != 200:
            sys.exit(f"Your Etsy sign-in has expired. To sign in again, {hint('auth')}.")
        new = r.json()
        if self.tok.get("user_id") or "." in self.tok.get("access_token", ""):
            new.setdefault("user_id", self.user_id)
        self.tok = new
        save_tokens(self.tok)

    def call(self, method, path, **kw):
        # A POST that fails part-way may still have gone through on Etsy (e.g. a
        # draft got created), so only retry it when Etsy clearly didn't process it.
        safe_to_retry = method != "POST"
        last = None
        for attempt in range(5):
            if time.time() > self.tok.get("expires_at", 0):
                self._refresh()
            headers = {"x-api-key": api_key_header(self.cfg),
                       "Authorization": "Bearer " + self.tok["access_token"]}
            url = path if path.startswith("http") else API + path
            for f in (kw.get("files") or {}).values():  # rewind uploads before a retry
                fh = f[1] if isinstance(f, tuple) else f
                if hasattr(fh, "seek"):
                    fh.seek(0)
            try:
                r = self.s.request(method, url, headers=headers, timeout=60, **kw)
            except requests.RequestException as e:
                last = EtsyError("Couldn't reach Etsy. Check your internet connection",
                                 detail=f"{method} {path}: {e!r}")
                if not safe_to_retry:
                    raise last
                pause(2 * (attempt + 1))
                continue
            finally:
                pause(PAUSE)
            if r.status_code == 401 and attempt == 0:
                self._refresh()
                continue
            if r.status_code == 429 or (r.status_code >= 500 and safe_to_retry):
                last = etsy_error(method, path, r)
                pause(2 * (attempt + 1))
                continue
            if r.status_code >= 400:
                raise etsy_error(method, path, r)
            return r.json() if r.content else {}
        raise EtsyError("Etsy kept refusing or timing out (too many requests, or Etsy "
                        "is having problems). Wait a few minutes and try again",
                        detail=last.detail if last else "")

    @property
    def user_id(self):
        return str(self.tok.get("user_id") or self.tok["access_token"].split(".")[0])

    @property
    def shop_id(self):
        if not self._shop_id:
            shop = self.call("GET", f"/users/{self.user_id}/shops")
            if "results" in shop:
                shop = shop["results"][0]
            self._shop_id = shop["shop_id"]
            self.shop_name = shop.get("shop_name")
        return self._shop_id

    def all_listings(self):
        out = {}
        for st in STATES:
            offset = 0
            while True:
                page = self.call("GET", f"/shops/{self.shop_id}/listings",
                                 params={"state": st, "limit": 100, "offset": offset})
                for l in page.get("results", []):
                    out[l["listing_id"]] = l
                offset += 100
                if offset >= page.get("count", 0):
                    break
        return list(out.values())

    def sections(self):
        res = self.call("GET", f"/shops/{self.shop_id}/sections").get("results", [])
        return {s["shop_section_id"]: s["title"] for s in res}

    def inventory(self, listing_id):
        return self.call("GET", f"/listings/{listing_id}/inventory")

    def images(self, listing_id):
        res = self.call("GET", f"/listings/{listing_id}/images").get("results", [])
        return sorted(res, key=lambda i: i.get("rank") or 0)

    def setup(self):
        """What a new listing can choose from: the shop's delivery profiles, processing
        times, print partners and returns policies, and Etsy's categories."""
        def get(path):
            return self.call("GET", path).get("results", [])

        shop = f"/shops/{self.shop_id}"
        return {
            "delivery": [{"id": p["shipping_profile_id"], "name": p.get("title") or "Delivery profile"}
                         for p in get(shop + "/shipping-profiles") if not p.get("is_deleted")],
            "processing": [{"id": p["readiness_state_id"], "name": processing_name(p)}
                           for p in get(shop + "/readiness-state-definitions")],
            "partners": [{"id": p["production_partner_id"], "name": p.get("partner_name") or "Print partner"}
                         for p in get(shop + "/production-partners")],
            "returns": [{"id": p["return_policy_id"], "name": returns_name(p)}
                        for p in get(shop + "/policies/return")],
            "categories": flat_categories(get("/seller-taxonomy/nodes")),
        }


# ----------------------------------------------------------------------------
# Helpers
# ----------------------------------------------------------------------------
def processing_name(p):
    low, high = p.get("min_processing_days"), p.get("max_processing_days")
    days = p.get("processing_days_display_label") or (f"{low} - {high} days" if high else "")
    kind = {"ready_to_ship": "Ready to send", "made_to_order": "Made to order"}.get(p.get("readiness_state"), "")
    return ": ".join(x for x in (kind, days) if x) or "Processing time"


def returns_name(p):
    kinds = [k for k, on in (("returns", p.get("accepts_returns")), ("exchanges", p.get("accepts_exchanges"))) if on]
    if not kinds:
        return "No returns or exchanges"
    days = f" within {p['return_deadline']} days" if p.get("return_deadline") else ""
    return (" and ".join(kinds) + days).capitalize()


def flat_categories(nodes, above=""):
    """Etsy's tree of categories as a list: {"id", "name"}, e.g. "Art > Prints > Giclee"."""
    out = []
    for n in nodes:
        name = above + n["name"]
        out.append({"id": n["id"], "name": name})
        out += flat_categories(n.get("children") or [], name + " > ")
    return out


def partner_ids(listing):
    """Etsy takes production_partner_ids, but gives back production_partners."""
    return listing.get("production_partner_ids") or [
        p["production_partner_id"] for p in listing.get("production_partners") or []]


def money(p):
    """Etsy returns prices as {amount, divisor, currency_code}."""
    if isinstance(p, dict):
        return round(p["amount"] / p["divisor"], 2)
    return round(float(p), 2)


def variation_key(product):
    parts = []
    for pv in product.get("property_values", []):
        parts.append(f"{pv.get('property_name', '')}: {', '.join(pv.get('values', []))}")
    return " | ".join(parts)


def inventory_to_put_body(inv):
    """Turn a GET inventory response into a valid PUT body."""
    products = []
    for p in inv["products"]:
        if p.get("is_deleted"):
            continue
        offerings = []
        for o in p["offerings"]:
            if o.get("is_deleted"):
                continue
            off = {"price": money(o["price"]), "quantity": int(o["quantity"]),
                   "is_enabled": bool(o["is_enabled"])}
            if o.get("readiness_state_id"):
                off["readiness_state_id"] = o["readiness_state_id"]
            offerings.append(off)
        products.append({
            "sku": p.get("sku") or "",
            "property_values": [{
                "property_id": pv["property_id"],
                "value_ids": pv.get("value_ids", []),
                "scale_id": pv.get("scale_id"),
                "property_name": pv.get("property_name"),
                "values": pv.get("values", []),
            } for pv in p.get("property_values", [])],
            "offerings": offerings,
        })
    body = {"products": products}
    for k in ["price_on_property", "quantity_on_property", "sku_on_property",
              "readiness_state_on_property"]:
        if k in inv and inv[k] is not None:
            body[k] = inv[k]
    return body


def live_products(inv):
    return [p for p in inv.get("products", []) if not p.get("is_deleted")]


def first_offering(product):
    return next((o for o in product.get("offerings", []) if not o.get("is_deleted")), None)


def check_on_property(inv, changes):
    """Etsy rejects an inventory where e.g. the price differs between sizes but the
    listing says prices don't vary by size. Returns a plain-English problem or None."""
    products = live_products(inv)
    edited = {f for ch in changes.values() for f in ch}
    for field, flag in ON_PROPERTY.items():
        if field not in edited:
            continue
        props = set(inv.get(flag) or [])
        groups = {}
        for p in products:
            o = first_offering(p)
            if not o:
                continue
            ch = changes.get(variation_key(p), {})
            if field in ch:
                val = ch[field]
            elif field == "price":
                val = money(o["price"])
            elif field == "quantity":
                val = int(o["quantity"])
            else:
                val = p.get("sku") or ""
            group = tuple(sorted((pv["property_id"], tuple(pv.get("values", [])))
                                 for pv in p.get("property_values", [])
                                 if pv["property_id"] in props))
            groups.setdefault(group, set()).add(val)
        if any(len(vals) > 1 for vals in groups.values()):
            label = LABELS[field]
            if not props:
                return (f"this listing has one {label} for all its options, so every row "
                        f"of it in variations.csv needs the same {label}. To give options "
                        f"different {label}s, turn that on for the listing on Etsy, then export again")
            names = sorted({pv.get("property_name", "")
                            for p in products for pv in p.get("property_values", [])
                            if pv["property_id"] in props})
            return (f"on this listing the {label} only changes with {' and '.join(names)}, "
                    f"so rows with the same {' and '.join(names)} need the same {label}")
    return None


def parse_price(s):
    s = str(s or "").replace("£", "").replace(",", "").strip()
    return round(float(s), 2)  # ValueError if not a number


def parse_quantity(s):
    q = float(str(s or "").replace(",", "").strip())  # ValueError if not a number
    if q != int(q):
        raise ValueError
    return int(q)


def shown(v, width=60):
    """A short, readable version of a value for the change preview."""
    if isinstance(v, bool):
        v = "yes" if v else "no"
    elif isinstance(v, list):
        v = ", ".join(map(str, v))
    v = " ".join(str(v).split())
    if not v:
        return "(empty)"
    return v if len(v) <= width else v[:width - 3] + "..."


def norm_text(v):
    return str(v if v is not None else "").replace("\r\n", "\n").strip()


def with_inventory_changes(body, changes):
    """A copy of a PUT inventory body with the variations.csv changes applied."""
    body = json.loads(json.dumps(body))
    for p in body["products"]:
        ch = changes.get(variation_key(p))
        if not ch:
            continue
        if "sku" in ch:
            p["sku"] = ch["sku"]
        for o in p["offerings"]:
            for f in ("price", "quantity", "is_enabled"):
                if f in ch:
                    o[f] = ch[f]
    return body


def norm_list(s):
    return [t.strip() for t in str(s or "").split(",") if t.strip()]


def norm_bool(s):
    return str(s).strip().lower() in ("true", "yes", "1", "y")


def listing_row(l, sections):
    return {
        "listing_id": l["listing_id"],
        "url": l.get("url", ""),
        "state": l.get("state", ""),
        "title": l.get("title", ""),
        "description": l.get("description", ""),
        "tags": ", ".join(l.get("tags") or []),
        "materials": ", ".join(l.get("materials") or []),
        "section": sections.get(l.get("shop_section_id"), ""),
        "should_auto_renew": l.get("should_auto_renew", ""),
        "shipping_profile_id": l.get("shipping_profile_id") or "",
        "type": l.get("listing_type") or l.get("type", ""),
        "taxonomy_id": l.get("taxonomy_id", ""),
        "who_made": l.get("who_made", ""),
        "when_made": l.get("when_made", ""),
    }


def variation_rows(l, inv):
    rows = []
    for p in inv.get("products", []):
        if p.get("is_deleted"):
            continue
        o = next((o for o in p["offerings"] if not o.get("is_deleted")), None)
        if not o:
            continue
        rows.append({
            "listing_id": l["listing_id"], "listing_title": l.get("title", "")[:60],
            "variation": variation_key(p), "sku": p.get("sku") or "",
            "price": f"{money(o['price']):.2f}", "quantity": o["quantity"],
            "is_enabled": o["is_enabled"],
        })
    return rows


def read_csv(path):
    with open(path, newline="", encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def write_csv(path, cols, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)


def validate_listing(title, tags):
    problems = []
    if len(title) > 140:
        problems.append(f"title is {len(title)} characters (Etsy max is 140)")
    if len(tags) > 13:
        problems.append(f"{len(tags)} tags (Etsy max is 13)")
    for t in tags:
        if len(t) > 20:
            problems.append(f"tag '{t}' is over 20 characters")
    return problems


def open_log(name):
    os.makedirs(LOG_DIR, exist_ok=True)
    path = os.path.join(LOG_DIR, f"{name}_{datetime.now():%Y-%m-%d_%H%M%S}.csv")
    f = open(path, "w", newline="", encoding="utf-8-sig", buffering=1)  # line-buffered: survives a crash
    w = csv.writer(f)
    w.writerow(["listing_id", "what", "result", "detail"])
    return path, f, w


# ----------------------------------------------------------------------------
# export
# ----------------------------------------------------------------------------
def same_value(field, a, b):
    """Do two spreadsheet values mean the same thing?"""
    if field in ("tags", "materials"):
        return norm_list(a) == norm_list(b)
    if field in ("should_auto_renew", "is_enabled"):
        return norm_bool(a) == norm_bool(b)
    if field in ("price", "quantity"):
        try:
            parse = parse_price if field == "price" else parse_quantity
            return parse(a) == parse(b)
        except (ValueError, OverflowError):
            pass  # not a number yet: compare what was typed
    a, b = (str("" if v is None else v).replace("\r\n", "\n").strip() for v in (a, b))
    return a.lower() == b.lower() if field == "state" else a == b


def snapshot_rows(snap):
    """The spreadsheet rows for a downloaded shop: (listing rows, variation rows)."""
    sections = {int(k): v for k, v in snap["sections"].items()}
    lrows = [listing_row(l, sections) for l in snap["listings"].values()]
    vrows = []
    for lid, l in snap["listings"].items():
        if snap["inventories"].get(lid):
            vrows += variation_rows(l, snap["inventories"][lid])
    return lrows, vrows


def keep_unsent(old, snap, lrows, vrows):
    """Put edits that haven't been sent onto the rows of a fresh download.

    If Etsy's value changed too, the edit is kept but held back (snap["conflicts"]) until
    the user picks one, so neither is lost quietly. Returns (number kept, what was lost)."""
    if not old:
        return 0, []
    held = {(c["listing_id"], c["variation"], c["field"]) for c in find_conflicts(old)}
    old_lrows, old_vrows = snapshot_rows(old)
    kept, lost = 0, []
    snap["conflicts"] = []
    for path, fields, before, now in (
            (LISTINGS_CSV, EDITABLE, old_lrows, lrows),
            (VARIATIONS_CSV, ["price", "quantity", "sku", "is_enabled"], old_vrows, vrows)):
        if not os.path.exists(path):
            continue

        def key(r):
            return str(r.get("listing_id") or "").strip(), (r.get("variation") or "").strip()
        before, now = ({key(r): r for r in rows} for rows in (before, now))
        for row in read_csv(path):
            k = lid, variation = key(row)
            if k not in before:
                continue
            for f in fields:
                mine = row.get(f)
                if mine is None or same_value(f, mine, before[k][f]):
                    continue
                if k not in now:
                    if lid in snap["listings"] and lid not in snap["inventories"]:
                        raise EtsyError(f"couldn't download the prices for listing {lid}, which has "
                                        f"changes you haven't sent. Nothing was changed, so your "
                                        f"edits are safe. Try again in a few minutes")
                    lost.append(f"{lid}: your unsent {LABELS[f]}"
                                + (f" for {variation}" if variation else "")
                                + f" ({shown(mine, 200)}) was removed, because "
                                + ("that size" if lid in snap["listings"] else "the listing")
                                + " is no longer on Etsy")
                    continue
                theirs = now[k][f]
                if same_value(f, mine, theirs):
                    continue  # Etsy already has it
                if (lid, variation, f) in held or not same_value(f, theirs, before[k][f]):
                    snap["conflicts"].append({"listing_id": lid, "variation": variation, "field": f})
                now[k][f] = mine
                kept += 1
    return kept, lost


def find_conflicts(snap):
    """Edits held back because Etsy's value changed too, while the edit is still there."""
    if not snap.get("conflicts"):
        return []
    lrows, vrows = snapshot_rows(snap)
    on_etsy = {(str(r["listing_id"]), r.get("variation", ""), f): r[f]
               for rows, fields in ((lrows, EDITABLE), (vrows, ["price", "quantity", "sku", "is_enabled"]))
               for r in rows for f in fields}
    edited = {}
    for path in (LISTINGS_CSV, VARIATIONS_CSV):
        if os.path.exists(path):
            for r in read_csv(path):
                edited[(r.get("listing_id") or "", (r.get("variation") or "").strip(), path)] = r
    out = []
    for c in snap["conflicts"]:
        lid, variation, f = c["listing_id"], c["variation"], c["field"]
        path = LISTINGS_CSV if f in EDITABLE else VARIATIONS_CSV
        row, k = edited.get((lid, variation, path)), (lid, variation, f)
        if row and k in on_etsy and row.get(f) is not None and not same_value(f, row[f], on_etsy[k]):
            out.append({**c, "mine": row[f], "etsy": on_etsy[k]})
    return out


def forget_settled_conflicts(snap):
    """After an edit: one put back to Etsy's value no longer needs a choice."""
    if snap.get("conflicts"):
        snap["conflicts"] = [{k: c[k] for k in ("listing_id", "variation", "field")} for c in find_conflicts(snap)]
        save_snapshot(snap)


def conflict_text(c):
    return (f"{c['listing_id']}: the {LABELS[c['field']]}"
            + (f" for {c['variation']}" if c["variation"] else "")
            + f" was also changed on Etsy. Yours: {shown(c['mine'], 80)}. "
              f"On Etsy now: {shown(c['etsy'], 80)}. Choose which to keep")


def settle_conflict(conflict, keep_mine):
    """Keep the user's value (it can then be sent) or go back to the one on Etsy."""
    with FILES_LOCK:
        snap = load_snapshot()
        where = ("listing_id", "variation", "field")
        match = [c for c in find_conflicts(snap) if all(c[k] == conflict[k] for k in where)]
        if not match:
            return False
        if not keep_mine:
            c = match[0]
            path, cols = ((LISTINGS_CSV, LISTING_COLS) if c["field"] in EDITABLE
                          else (VARIATIONS_CSV, VARIATION_COLS))
            rows = read_csv(path)
            for r in rows:
                if (r.get("listing_id"), (r.get("variation") or "").strip()) == (c["listing_id"], c["variation"]):
                    r[c["field"]] = c["etsy"]
            write_csv(path, cols, rows)
        snap["conflicts"] = [c for c in snap["conflicts"] if any(c[k] != conflict[k] for k in where)]
        save_snapshot(snap)
    return True


def snapshot_age(snap):
    """Seconds since the shop was downloaded (times without a zone are this computer's)."""
    try:
        then = datetime.fromisoformat(snap["exported_at"]).astimezone()
    except (KeyError, TypeError, ValueError):
        return float("inf")
    return (datetime.now().astimezone() - then).total_seconds()


def prune_backups():
    """Delete backups over KEEP_BACKUPS_DAYS old, but always keep the newest. Returns how many."""
    stamped = []
    for name in os.listdir(BACKUP_DIR) if os.path.isdir(BACKUP_DIR) else []:
        m = re.fullmatch(r"export_(\d{4}-\d\d-\d\d_\d{6})\.json", name)
        if m:
            try:
                stamped.append((datetime.strptime(m.group(1), "%Y-%m-%d_%H%M%S"), name))
            except ValueError:
                pass  # not one of ours
    limit, gone = datetime.now() - timedelta(days=KEEP_BACKUPS_DAYS), 0
    for when, name in sorted(stamped)[:-1]:
        if when < limit:
            try:
                os.remove(os.path.join(BACKUP_DIR, name))
                gone += 1
            except OSError:
                pass  # open in another program: next time
    return gone


def cmd_export(args):
    started = datetime.now().astimezone()  # the copy is as old as the start of the download
    etsy = Etsy(load_config())
    print(f"Shop ID: {etsy.shop_id}. Downloading listings...")
    listings = etsy.all_listings()
    sections = etsy.sections()
    print(f"Found {len(listings)} listings. Downloading prices and variations "
          f"(about {len(listings) * PAUSE / 60 + 1:.0f} min)...")
    inventories = {}
    for i, l in enumerate(listings, 1):
        try:
            inventories[str(l["listing_id"])] = etsy.inventory(l["listing_id"])
        except EtsyError as e:
            print(f"  ! couldn't download prices for listing {l['listing_id']}, so its "
                  f"sizes won't be in variations.csv. {e}")
        progress(i, len(listings))
        if i % 50 == 0:
            print(f"  {i}/{len(listings)}")

    listings.sort(key=lambda l: (l.get("state") != "active", l.get("title", "")))
    snap = {"exported_at": started.isoformat(), "shop_id": etsy.shop_id,
            "shop_name": etsy.shop_name,
            "sections": {str(k): v for k, v in sections.items()},
            "listings": {str(l["listing_id"]): l for l in listings},
            "inventories": inventories}
    os.makedirs(BACKUP_DIR, exist_ok=True)
    stamped = os.path.join(BACKUP_DIR, f"export_{datetime.now():%Y-%m-%d_%H%M%S}.json")
    with open(stamped, "w", encoding="utf-8") as f:
        json.dump(snap, f)
    prune_backups()

    lrows, vrows = snapshot_rows(snap)
    kept, lost = 0, []
    with FILES_LOCK:
        photos = {}
        if not getattr(args, "discard", False):
            kept, lost = keep_unsent(load_snapshot(), snap, lrows, vrows)
            waiting = load_new_photos()
            photos = {k: v for k, v in waiting.items() if k in snap["listings"]}
            kept += sum(map(len, photos.values()))
            lost += [f"{k}: your new photos were removed, because the listing is no longer on Etsy"
                     for k in waiting if k not in photos]
        write_csv(LISTINGS_CSV, LISTING_COLS, lrows)
        write_csv(VARIATIONS_CSV, VARIATION_COLS, vrows)
        save_new_photos(photos)
        # last: if this stops halfway, sending still compares with the old copy and skips what moved
        save_snapshot(snap)
    clashes = find_conflicts(snap)
    if not os.path.exists(NEW_LISTINGS_CSV):
        write_csv(NEW_LISTINGS_CSV, NEW_COLS, [])
    print(f"\nDone.\n  listings.csv    {len(lrows)} listings (titles, descriptions, tags, sections...)"
          f"\n  variations.csv  {len(vrows)} rows (price, quantity, SKU for every size/option)"
          f"\n  backup saved in {os.path.relpath(stamped, HERE)}")
    if kept:
        print(f"\nKept {kept} change(s) you haven't sent yet.")
    for c in clashes:
        print("  ! " + conflict_text(c))
    for line in lost:
        print("  ! " + line)
    return {"listings": len(lrows), "kept": kept, "conflicts": len(clashes), "lost": lost}


# ----------------------------------------------------------------------------
# apply
# ----------------------------------------------------------------------------
def plan_changes(snap):
    """Compare the edited CSVs with the last export. Returns (listing_changes, inv_changes, problems)."""
    sections = snap["sections"]
    name_to_section = {v.strip().lower(): int(k) for k, v in sections.items()}
    conflicts = find_conflicts(snap)
    listing_changes, problems = {}, [conflict_text(c) for c in conflicts]
    held = {(c["listing_id"], c["variation"], c["field"]) for c in conflicts}

    for row in read_csv(LISTINGS_CSV):
        lid = str(row.get("listing_id", "")).strip()
        if not lid:
            continue
        old = snap["listings"].get(lid)
        if not old:
            problems.append(f"{lid}: not in the last export (new listings go in new_listings.csv)")
            continue
        before = listing_row(old, {int(k): v for k, v in sections.items()})
        ch = {}
        for f in EDITABLE:
            if f not in row or (lid, "", f) in held:
                continue
            new_v, old_v = row[f], before[f]
            if f in ("tags", "materials"):
                if norm_list(new_v) != norm_list(old_v):
                    ch[f] = norm_list(new_v)
            elif f == "should_auto_renew":
                if norm_bool(new_v) != norm_bool(old_v):
                    ch[f] = norm_bool(new_v)
            elif f == "section":
                if new_v.strip() != str(old_v).strip():
                    if new_v.strip() and new_v.strip().lower() not in name_to_section:
                        problems.append(f"{lid}: section '{new_v}' doesn't exist in your shop "
                                        f"(create it on Etsy first)")
                        continue
                    ch["shop_section_id"] = name_to_section.get(new_v.strip().lower(), 0)
            elif f == "state":
                nv = new_v.strip().lower()
                if nv != str(old_v).strip().lower():
                    if nv not in ("active", "inactive"):
                        problems.append(f"{lid}: state can only be changed to active or inactive")
                        continue
                    ch["state"] = nv
            else:
                if str(new_v).replace("\r\n", "\n").strip() != str(old_v).replace("\r\n", "\n").strip():
                    ch[f] = new_v.replace("\r\n", "\n").strip()
        if ch:
            t = ch.get("title", before["title"])
            tg = ch.get("tags", norm_list(before["tags"]))
            bad = validate_listing(t, tg)
            if bad:
                problems.append(f"{lid}: " + "; ".join(bad))
                continue
            listing_changes[lid] = ch

    inv_changes = {}
    if os.path.exists(VARIATIONS_CSV):
        for row in read_csv(VARIATIONS_CSV):
            lid = str(row.get("listing_id", "")).strip()
            inv = snap["inventories"].get(lid)
            if not lid or not inv:
                continue
            key = (row.get("variation") or "").strip()
            label = f"{lid} [{key or 'no options'}]"
            prod = next((p for p in live_products(inv) if variation_key(p) == key), None)
            o = first_offering(prod) if prod else None
            if not o:
                problems.append(f"{label}: this size/option wasn't found. Add or remove "
                                f"sizes on Etsy itself, then export again")
                continue
            ch = {}
            try:
                price = parse_price(row.get("price"))
            except ValueError:
                problems.append(f"{label}: price '{row.get('price')}' isn't a number")
                continue
            try:
                qty = parse_quantity(row.get("quantity"))
            except ValueError:
                problems.append(f"{label}: quantity '{row.get('quantity')}' isn't a whole number")
                continue
            if price != money(o["price"]):
                if price < 0.20:
                    problems.append(f"{label}: price {price:.2f} is below Etsy's minimum of 0.20")
                    continue
                ch["price"] = price
            if qty != int(o["quantity"]):
                if not 0 <= qty <= 999:
                    problems.append(f"{label}: quantity {qty} must be between 0 and 999")
                    continue
                ch["quantity"] = qty
            if (row.get("sku") or "").strip() != (prod.get("sku") or ""):
                ch["sku"] = (row.get("sku") or "").strip()
            if "is_enabled" in row and norm_bool(row["is_enabled"]) != bool(o["is_enabled"]):
                ch["is_enabled"] = norm_bool(row["is_enabled"])
            ch = {f: v for f, v in ch.items() if (lid, key, f) not in held}
            if ch:
                inv_changes.setdefault(lid, {})[key] = ch

    for lid in list(inv_changes):
        bad = check_on_property(snap["inventories"][lid], inv_changes[lid])
        if bad:
            problems.append(f"{lid}: price/quantity/SKU changes skipped, because {bad}")
            del inv_changes[lid]
    return listing_changes, inv_changes, problems


MAX_PHOTOS = 20  # on one listing


def load_new_photos():
    """Photos waiting to be added to existing listings: {listing_id: [path, ...]}."""
    if not os.path.exists(NEW_PHOTOS_FILE):
        return {}
    with open(NEW_PHOTOS_FILE, encoding="utf-8") as f:
        return json.load(f)


def save_new_photos(photos):
    photos = {str(k): v for k, v in photos.items() if v}
    if photos or os.path.exists(NEW_PHOTOS_FILE):
        with open(NEW_PHOTOS_FILE, "w", encoding="utf-8") as f:
            json.dump(photos, f, indent=2)


def photo_path(p):
    return p if os.path.isabs(p) else os.path.join(HERE, p)


def plan_photos(snap):
    """New photos that can be sent: ({listing_id: [path, ...]}, problems)."""
    ready, problems = {}, []
    for lid, paths in load_new_photos().items():
        if lid not in snap["listings"]:
            continue
        for p in paths:
            if os.path.isfile(photo_path(p)):
                ready.setdefault(lid, []).append(p)
            else:
                problems.append(f"{lid}: the photo {os.path.basename(p)} can't be found. "
                                f"Remove it and add it again")
    return ready, problems


def change_field(api_key):
    """The listings.csv column that an API change key came from."""
    return "section" if api_key == "shop_section_id" else api_key


def ask_about_conflicts(snap):
    """Let the user pick between their edit and a newer value on Etsy."""
    for c in find_conflicts(snap):
        print(conflict_text(c) + ".")
        choice = ask("Type mine or etsy, or press Enter to decide later: ").lower()
        if choice in ("mine", "etsy"):
            settle_conflict(c, choice == "mine")
    return load_snapshot()


def cmd_apply(args):
    if not os.path.exists(SNAPSHOT_FILE):
        sys.exit(f"First download your shop: {hint('export')}.")
    with open(SNAPSHOT_FILE, encoding="utf-8") as f:
        snap = json.load(f)
    if not getattr(args, "previewed", False) and (MENU_MODE or sys.stdin.isatty()):
        snap = ask_about_conflicts(snap)
    listing_changes, inv_changes, problems = plan_changes(snap)
    photos, photo_problems = plan_photos(snap)
    problems += photo_problems

    secmap = {int(k): v for k, v in snap["sections"].items()}
    if not getattr(args, "previewed", False):
        show_apply_preview(snap, secmap, listing_changes, inv_changes, problems, photos)
    if not listing_changes and not inv_changes and not photos:
        print("Nothing to change.")
        return 0
    if not args.go:
        if not MENU_MODE:
            print("\nThis was a dry run. Nothing was sent to Etsy.\n"
                  "When it looks right, run:  python etsy_bulk.py apply --go")
        return len(listing_changes) + len(inv_changes) + len(photos)
    return _send_changes(snap, secmap, listing_changes, inv_changes, photos)


def show_apply_preview(snap, secmap, listing_changes, inv_changes, problems, photos):
    print(f"Comparing your spreadsheets with the export from "
          f"{snap['exported_at'][:16].replace('T', ' ')}\n")
    for lid, ch in listing_changes.items():
        before = listing_row(snap["listings"][lid], secmap)
        print(f"  {lid}  {shown(before['title'], 50)}")
        for k, v in ch.items():
            f = change_field(k)
            new = (secmap.get(v) or "(no section)") if f == "section" else v
            print(f"      {LABELS[f]}: {shown(before[f])}  ->  {shown(new)}")
    for lid, vs in inv_changes.items():
        inv = snap["inventories"][lid]
        print(f"  {lid}  {shown(snap['listings'][lid]['title'], 50)}")
        for key, ch in vs.items():
            p = next(p for p in live_products(inv) if variation_key(p) == key)
            o = first_offering(p)
            old = {"price": f"{money(o['price']):.2f}", "quantity": o["quantity"],
                   "sku": p.get("sku") or "", "is_enabled": bool(o["is_enabled"])}
            parts = [f"{LABELS[f]} {shown(old[f], 30)} -> "
                     f"{shown(f'{v:.2f}' if f == 'price' else v, 30)}"
                     for f, v in ch.items()]
            print(f"      [{key or 'no options'}] " + ", ".join(parts))
    for lid, paths in photos.items():
        print(f"  {lid}  {shown(snap['listings'][lid]['title'], 50)}")
        print("      new photos: " + ", ".join(os.path.basename(p) for p in paths))
    activations = sum(1 for c in listing_changes.values() if c.get("state") == "active")
    print(f"\n{len(listing_changes)} listings with detail changes, "
          f"{len(inv_changes)} listings with price/quantity/SKU changes.")
    if activations:
        print(f"Note: {activations} listing(s) will be set to active. Etsy charges its "
              f"listing fee when a listing is activated.")
    if problems:
        print(f"\n{len(problems)} row(s) will be SKIPPED:")
        for p in problems:
            print("  - " + p)


def mark_sent_details(snap, lid, changes):
    """Record in the snapshot that Etsy now has these listing details."""
    listing = snap["listings"][lid]
    for k, v in changes.items():
        if k == "shop_section_id":
            listing[k] = v or None
        elif k == "shipping_profile_id":
            listing[k] = int(v) if str(v).isdigit() else (v or None)
        else:
            listing[k] = v


def mark_sent_inventory(snap, lid, changes):
    """Record in the snapshot that Etsy now has these prices/quantities/SKUs."""
    for p in live_products(snap["inventories"][lid]):
        ch = changes.get(variation_key(p))
        if not ch:
            continue
        if "sku" in ch:
            p["sku"] = ch["sku"]
        o = first_offering(p)
        if "price" in ch:
            cur = o["price"].get("currency_code", "GBP") if isinstance(o["price"], dict) else "GBP"
            o["price"] = {"amount": int(round(ch["price"] * 100)), "divisor": 100,
                          "currency_code": cur}
        for f in ("quantity", "is_enabled"):
            if f in ch:
                o[f] = ch[f]


def save_snapshot(snap):
    with open(SNAPSHOT_FILE + ".tmp", "w", encoding="utf-8") as f:
        json.dump(snap, f)
    os.replace(SNAPSHOT_FILE + ".tmp", SNAPSHOT_FILE)  # never leaves half a file


def load_snapshot():
    if not os.path.exists(SNAPSHOT_FILE):
        return {}
    with open(SNAPSHOT_FILE, encoding="utf-8") as f:
        return json.load(f)


def add_to_downloaded_shop(listing, inv):
    """Add a listing Etsy just made to the snapshot and spreadsheets, as if exported."""
    snap = load_snapshot()
    if not snap:
        return
    lid = str(listing["listing_id"])
    snap["listings"][lid] = listing
    snap["inventories"][lid] = inv
    save_snapshot(snap)
    sections = {int(k): v for k, v in snap["sections"].items()}
    if os.path.exists(LISTINGS_CSV):
        write_csv(LISTINGS_CSV, LISTING_COLS, read_csv(LISTINGS_CSV) + [listing_row(listing, sections)])
    if os.path.exists(VARIATIONS_CSV):
        write_csv(VARIATIONS_CSV, VARIATION_COLS, read_csv(VARIATIONS_CSV) + variation_rows(listing, inv))


def remove_from_downloaded_shop(ids):
    """Forget deleted listings in the snapshot and spreadsheets."""
    ids = {str(i) for i in ids}
    save_new_photos({k: v for k, v in load_new_photos().items() if k not in ids})
    snap = load_snapshot()
    if snap:
        for i in ids:
            snap["listings"].pop(i, None)
            snap["inventories"].pop(i, None)
        save_snapshot(snap)
    for path, cols in ((LISTINGS_CSV, LISTING_COLS), (VARIATIONS_CSV, VARIATION_COLS)):
        if os.path.exists(path):
            write_csv(path, cols, [r for r in read_csv(path) if r.get("listing_id") not in ids])


def _send_changes(snap, secmap, listing_changes, inv_changes, photos):
    etsy = Etsy(load_config())
    log_path, logf, log = open_log("apply")
    ok = fail = done = 0
    total = len(photos) + len(listing_changes) + len(inv_changes)
    try:
        # photos first: Etsy won't make a listing live without one
        ok0, fail0, unfinished = _send_photos(etsy, photos, log, total)
        ok, fail, done, step = _send_details(etsy, snap, secmap, listing_changes, log, total,
                                             len(photos), unfinished)
        ok, fail = ok + ok0, fail + fail0
        ok2, fail2, done2, _ = _send_inventory(etsy, snap, inv_changes, log, total, step)
        ok, fail, done = ok + ok2, fail + fail2, done + done2
    finally:
        logf.close()
        save_snapshot(snap)  # so what was sent no longer shows as a pending change
    already = f", {done} were already done on an earlier run" if done else ""
    print(f"\nFinished: {ok} updates succeeded, {fail} failed{already}. "
          f"Log: {os.path.relpath(log_path, HERE)}")
    if fail:
        print(f"If a listing was changed on Etsy since your download, download your shop "
              f"again ({hint('export')}). Your edits are kept.")
    return {"ok": ok, "failed": fail, "already_done": done,
            "log": os.path.relpath(log_path, HERE)}


def _send_photos(etsy, photos, log, total):
    """Add each listing's new photos after the ones it has. A photo stops waiting the moment
    Etsy has it, so sending again never adds it twice. Also gives the listings left unfinished."""
    ok = fail = 0
    unfinished = set()
    for step, (lid, paths) in enumerate(photos.items(), 1):
        progress(step, total)
        p = None
        try:
            have = [i.get("rank") or 0 for i in etsy.images(lid)]
            if len(have) + len(paths) > MAX_PHOTOS:
                raise EtsyError(f"a listing can have at most {MAX_PHOTOS} photos. This one has "
                                f"{len(have)} on Etsy and {len(paths)} more to add")
            last = max([len(have), *have])
            for n, p in enumerate(paths, 1):
                with open(photo_path(p), "rb") as fh:
                    etsy.call("POST", f"/shops/{etsy.shop_id}/listings/{lid}/images",
                              files={"image": (os.path.basename(p), fh)}, data={"rank": last + n})
                waiting = load_new_photos()
                waiting[lid].remove(p)
                save_new_photos(waiting)
                log.writerow([lid, "photo: " + os.path.basename(p), "ok", ""])
            ok += 1
        except EtsyError as e:
            unfinished.add(lid)
            what = "photo: " + os.path.basename(p) if p else "photos"
            log.writerow([lid, what, "FAILED", log_detail(e)])
            print(f"  ! {lid}: {what} wasn't added: {e}" if p else f"  ! {lid}: {e}")
            fail += 1
    return ok, fail, unfinished


def _send_details(etsy, snap, secmap, listing_changes, log, total, step, unfinished):
    ok = fail = done = 0
    for lid, ch in listing_changes.items():
        step += 1
        progress(step, total)
        fields = [change_field(k) for k in ch]
        try:
            if lid in unfinished and ch.get("state") == "active":
                raise EtsyError("not made live, because its new photos haven't all been added")
            # Don't overwrite edits made on Etsy since the export, and don't resend
            # changes that already went through on an earlier run.
            live = etsy.call("GET", f"/listings/{lid}")
            now = listing_row(live, secmap)
            then = listing_row(snap["listings"][lid], secmap)
            moved, todo = [], {}
            for k, v in ch.items():
                f = change_field(k)
                wanted = (secmap.get(v, "") if f == "section" else
                          ", ".join(v) if isinstance(v, list) else v)
                if norm_text(now[f]) == norm_text(wanted):
                    continue  # already done
                if norm_text(now[f]) != norm_text(then[f]):
                    moved.append(LABELS[f])
                todo[k] = v
            if moved:
                raise EtsyError(f"the {', '.join(moved)} was changed on Etsy since your "
                                f"export, so this listing was skipped to avoid overwriting "
                                f"it. Your edit is kept: export again, then choose which to keep")
            if not todo:
                log.writerow([lid, "details: " + ", ".join(fields), "already done", ""])
                mark_sent_details(snap, lid, ch)
                done += 1
                continue
            data = {k: (",".join(v) if isinstance(v, list) else
                        ("true" if v is True else "false" if v is False else v))
                    for k, v in todo.items()}
            etsy.call("PATCH", f"/shops/{etsy.shop_id}/listings/{lid}", data=data)
            log.writerow([lid, "details: " + ", ".join(change_field(k) for k in todo), "ok",
                          json.dumps(todo, ensure_ascii=False)])
            mark_sent_details(snap, lid, ch)
            ok += 1
        except EtsyError as e:
            log.writerow([lid, "details: " + ", ".join(fields), "FAILED", log_detail(e)])
            print(f"  ! {lid}: {e}")
            fail += 1
    return ok, fail, done, step


def _send_inventory(etsy, snap, inv_changes, log, total, step):
    ok = fail = done = 0
    for lid, vs in inv_changes.items():
        step += 1
        progress(step, total)
        try:
            live = inventory_to_put_body(etsy.inventory(lid))
            then = inventory_to_put_body(snap["inventories"][lid])
            wanted = with_inventory_changes(then, vs)
            if live == wanted:
                log.writerow([lid, "price/qty/sku", "already done", ""])
                mark_sent_inventory(snap, lid, vs)
                done += 1
                continue
            if live != then:
                raise EtsyError("prices or sizes were changed on Etsy since your export, "
                                "so this listing was skipped to avoid overwriting them. "
                                "Your edits are kept: export again, then send them")
            etsy.call("PUT", f"/listings/{lid}/inventory", json=wanted)
            log.writerow([lid, "price/qty/sku", "ok", json.dumps(vs, ensure_ascii=False)])
            mark_sent_inventory(snap, lid, vs)
            ok += 1
        except EtsyError as e:
            log.writerow([lid, "price/qty/sku", "FAILED", log_detail(e)])
            print(f"  ! {lid}: {e}")
            fail += 1
    return ok, fail, done, step


# ----------------------------------------------------------------------------
# create
# ----------------------------------------------------------------------------
def check_new_listings(rows, name_to_section):
    """Check new_listings.csv rows. Returns (todo, bad_rows): todo is a list of
    (row, template_id, tags, section, images); bad_rows is (row_number, title, [problems])."""
    todo, bad_rows = [], []
    for i, r in enumerate(rows, 2):
        title = (r.get("title") or "").strip()
        tid = (r.get("template_listing_id") or "").strip()
        tags = norm_list(r.get("tags"))
        bad = validate_listing(title, tags)
        if not tid:
            bad.append("template_listing_id is empty")
        if not (r.get("description") or "").strip():
            bad.append("description is empty")
        sec = (r.get("section") or "").strip()
        if sec and name_to_section and sec.lower() not in name_to_section:
            bad.append(f"section '{sec}' doesn't exist in your shop")
        imgs = [p.strip() for p in (r.get("images") or "").split("|") if p.strip()]
        for p in imgs:
            full = p if os.path.isabs(p) else os.path.join(HERE, p)
            if not os.path.exists(full):
                bad.append(f"image not found: {p}")
        if len(imgs) > 20:
            bad.append("more than 20 images")
        if bad:
            bad_rows.append((i, title, bad))
        else:
            todo.append((r, tid, tags, sec, imgs))
    return todo, bad_rows


def cmd_create(args):
    if not os.path.exists(NEW_LISTINGS_CSV):
        write_csv(NEW_LISTINGS_CSV, NEW_COLS, [])
        sys.exit("Made an empty new_listings.csv. Fill it in, then run this again.")
    rows = [r for r in read_csv(NEW_LISTINGS_CSV) if (r.get("title") or "").strip()]
    if not rows:
        sys.exit("new_listings.csv has no rows with a title.")
    snap = load_snapshot()
    name_to_section = {v.strip().lower(): int(k) for k, v in snap.get("sections", {}).items()}
    todo, bad_rows = check_new_listings(rows, name_to_section)
    problems = [f"row {i} ({title[:40]!r}): " + "; ".join(bad) for i, title, bad in bad_rows]

    if not getattr(args, "previewed", False):
        print(f"{len(todo)} new listing(s) ready to create as DRAFTS:")
        for r, tid, tags, sec, imgs in todo:
            print(f"  - {r['title'][:70]!r}  (copying setup from {tid}, {len(imgs)} images)")
        if problems:
            print(f"\n{len(problems)} row(s) will be SKIPPED:")
            for p in problems:
                print("  - " + p)
    if not todo:
        return 0
    if not args.go:
        if not MENU_MODE:
            print("\nThis was a dry run. Nothing was sent to Etsy.\n"
                  "When it looks right, run:  python etsy_bulk.py create --go")
        return len(todo)

    templates = {}
    drafts = []
    for r, tid, tags, sec, imgs in todo:
        def prepare(etsy, r=r, tid=tid, tags=tags, sec=sec):
            return copy_template(etsy, templates, r, tid, tags, name_to_section.get(sec.lower()) if sec else None)
        drafts.append((r["title"].strip(), imgs, prepare))
    return create_drafts(drafts)


def copy_template(etsy, templates, r, tid, tags, section_id):
    """(createDraftListing fields, PUT inventory body or None) for a copy of a listing."""
    if tid not in templates:
        templates[tid] = (etsy.call("GET", f"/listings/{tid}"), etsy.inventory(tid))
    tl, tinv = templates[tid]
    try:
        put_body = inventory_to_put_body(tinv)
        first_off = put_body["products"][0]["offerings"][0]
        ltype = tl.get("listing_type") or tl.get("type") or "physical"
        data = {
            "title": r["title"].strip(),
            "description": r["description"].replace("\r\n", "\n").strip(),
            "price": first_off["price"],
            "quantity": first_off["quantity"],
            "who_made": tl["who_made"], "when_made": tl["when_made"],
            "taxonomy_id": tl["taxonomy_id"], "type": ltype,
            "tags": ",".join(tags or (tl.get("tags") or [])),
        }
    except KeyError as e:
        raise EtsyError(f"template listing {tid} is missing the '{e.args[0]}' "
                        f"detail, so it can't be copied. Try another template")
    except IndexError:
        raise EtsyError(f"template listing {tid} has no prices or sizes to copy. "
                        f"Try another template")
    if tl.get("materials"):
        data["materials"] = ",".join(tl["materials"])
    if tl.get("shipping_profile_id"):
        data["shipping_profile_id"] = tl["shipping_profile_id"]
    rs = tl.get("readiness_state_id") or first_off.get("readiness_state_id")
    if rs:
        data["readiness_state_id"] = rs
    elif ltype != "download":
        raise EtsyError(f"template listing {tid} has no processing time "
                        f"(processing profile) set. Etsy needs one for physical "
                        f"listings: set it on the template in Etsy, or pick another template")
    if partner_ids(tl):
        data["production_partner_ids"] = ",".join(map(str, partner_ids(tl)))
    for k in ("return_policy_id", "is_supply",
              "should_auto_renew", "is_personalizable", "personalization_is_required",
              "personalization_char_count_max", "personalization_instructions",
              "item_weight", "item_weight_unit", "item_length", "item_width",
              "item_height", "item_dimensions_unit"):
        v = tl.get(k)
        if v not in (None, "", []):
            data[k] = "true" if v is True else "false" if v is False else v
    sid = section_id or tl.get("shop_section_id")
    if sid:
        data["shop_section_id"] = sid
    for p in put_body["products"]:
        p["sku"] = ""  # don't duplicate the template's SKUs
    has_sizes = len(put_body["products"]) > 1 or put_body["products"][0]["property_values"]
    return data, put_body if has_sizes else None


def create_drafts(drafts):
    """Make draft listings on Etsy. drafts: (title, image paths, prepare), where
    prepare(etsy) gives the createDraftListing fields and the inventory (or None)."""
    etsy = Etsy(load_config())
    log_path, logf, log = open_log("create")
    created = []
    for i, (title, imgs, prepare) in enumerate(drafts):
        progress(i, len(drafts))
        nid = None
        try:
            data, put_body = prepare(etsy)
            new = etsy.call("POST", f"/shops/{etsy.shop_id}/listings", data=data)
            nid = new["listing_id"]
            if put_body:
                etsy.call("PUT", f"/listings/{nid}/inventory", json=put_body)
            for rank, p in enumerate(imgs, 1):
                full = p if os.path.isabs(p) else os.path.join(HERE, p)
                with open(full, "rb") as fh:
                    etsy.call("POST", f"/shops/{etsy.shop_id}/listings/{nid}/images",
                              files={"image": (os.path.basename(full), fh)},
                              data={"rank": rank})
            try:  # show the new draft in the spreadsheets right away
                add_to_downloaded_shop(etsy.call("GET", f"/listings/{nid}"), etsy.inventory(nid))
            except EtsyError:
                pass  # it's on Etsy; the next download will pick it up
            note = "digital: add the download files on Etsy" if data["type"] == "download" else ""
            log.writerow([nid, "created draft: " + title[:60], "ok", note])
            print(f"  + draft {nid}: {title[:60]}")
            created.append({"listing_id": nid, "title": title})
        except EtsyError as e:
            if nid:
                e = EtsyError(f"draft {nid} was created, but not finished: {e}. Fix or "
                              f"delete that draft on Etsy before running create again",
                              detail=getattr(e, "detail", ""))
            log.writerow([nid or "", "create: " + title[:60], "FAILED", log_detail(e)])
            print(f"  ! {title[:50]!r}: {e}")
    logf.close()
    progress(len(drafts), len(drafts))
    failed = len(drafts) - len(created)
    print(f"\nCreated {len(created)} draft(s), {failed} failed. Check them in "
          f"Shop Manager > Listings > Drafts, then publish. "
          f"Log: {os.path.relpath(log_path, HERE)}")
    return {"created": created, "failed": failed, "log": os.path.relpath(log_path, HERE)}


# ----------------------------------------------------------------------------
# a new listing from scratch (used by the desktop interface)
# ----------------------------------------------------------------------------
CUSTOM_OPTION = 513  # Etsy's property id for an option the seller names, such as Size
WHO_MADE = {"i_did", "someone_else", "collective"}


def when_made_choices():
    """The eras a print shop needs. Etsy's newest one ends with the current year.
    ASSUMPTION: its name changes each January (2020_2026 becomes 2020_2027)."""
    return [{"id": "made_to_order", "name": "Made to order"},
            {"id": f"2020_{datetime.now().year}", "name": "Already made, since 2020"},
            {"id": "2010_2019", "name": "Already made, 2010 to 2019"}]


def scratch_listing(item, setup, name_to_section):
    """Check a listing written from scratch and turn it into what Etsy needs.
    Returns (title, images, fields, inventory or None, [problems])."""
    def text(k):
        return str(item.get(k) or "").replace("\r\n", "\n").strip()

    title, tags = text("title"), norm_list(",".join(map(str, item.get("tags") or [])))
    bad = [] if title else ["Give it a title."]
    bad += [p[0].upper() + p[1:] + "." for p in validate_listing(title, tags)]
    if not text("description"):
        bad.append("Write a description.")
    download = text("type") == "download"

    rows, names = [], set()
    sizes = item.get("sizes") or []
    for n, s in enumerate(sizes, 1):
        name = "" if download else " ".join(str(s.get("name") or "").split())
        label = name or (f"Size {n}" if len(sizes) > 1 else "The listing")
        if not name and len(sizes) > 1:
            bad.append(f"Size {n} needs a name, such as A4.")
        if name.lower() in names and name:
            bad.append(f"There are two sizes called {name}.")
        if "(" in name or ")" in name:
            bad.append(f"{name}: Etsy doesn't allow brackets in a size's name.")
        names.add(name.lower())
        price = quantity = None
        try:
            price = parse_price(s.get("price"))
            if not price >= 0.20 or price == float("inf"):
                raise ValueError
        except ValueError:
            bad.append(f"{label}: type a price of £0.20 or more.")
        try:
            quantity = parse_quantity(s.get("quantity"))
            if not 1 <= quantity <= 999:
                raise ValueError
        except (ValueError, OverflowError):
            bad.append(f"{label}: stock must be a whole number from 1 to 999.")
        rows.append({"name": name, "price": price, "quantity": quantity, "sku": str(s.get("sku") or "").strip()})
    if not rows:
        bad.append("Add a price.")
    if download and len(rows) > 1:
        bad.append("A digital download has one price.")

    def chosen(key, options, problem, needed=True):
        ids = {str(o["id"]): o["id"] for o in options}
        v = text(key)
        if v in ids:
            return ids[v]
        if v or needed:
            bad.append(problem)
        return None

    category = chosen("category", setup["categories"], "Choose a category.")
    who = text("who_made")
    if who not in WHO_MADE:
        bad.append("Choose who makes it.")
    when = chosen("when_made", when_made_choices(), "Choose when it's made.")
    fields = {"title": title, "description": text("description"), "who_made": who, "when_made": when,
              "taxonomy_id": category, "type": "download" if download else "physical",
              "tags": ",".join(tags), "is_supply": "false",
              "should_auto_renew": "true" if item.get("renew") else "false"}
    processing = None
    if not download:
        fields["shipping_profile_id"] = chosen("delivery", setup["delivery"], "Choose a delivery profile.")
        processing = fields["readiness_state_id"] = chosen(
            "processing", setup["processing"], "Choose a processing time.")
        returns = chosen("returns", setup["returns"], "Choose a returns policy.", needed=bool(setup["returns"]))
        partner = chosen("partner", setup["partners"], "That print partner isn't in your shop any more.", needed=False)
        if returns:
            fields["return_policy_id"] = returns
        if partner:
            fields["production_partner_ids"] = str(partner)
    section = text("section")
    if section:
        if section.lower() in name_to_section:
            fields["shop_section_id"] = name_to_section[section.lower()]
        else:
            bad.append(f"The section '{section}' doesn't exist in your shop.")

    images = [str(p) for p in item.get("images") or []]
    if len(images) > 20:
        bad.append("A listing can have at most 20 photos.")
    if any(not os.path.exists(os.path.join(HERE, p)) for p in images):
        bad.append("A photo has gone missing. Remove it and add it again.")
    if bad:
        return title, images, fields, None, bad

    cheapest = min(rows, key=lambda r: r["price"])
    fields.update(price=cheapest["price"], quantity=cheapest["quantity"])
    named = bool(rows[0]["name"])
    inventory = None
    if named or rows[0]["sku"]:
        def product(r):
            offering = {"price": r["price"], "quantity": r["quantity"], "is_enabled": True}
            if processing:
                offering["readiness_state_id"] = processing
            return {"sku": r["sku"], "offerings": [offering], "property_values": [{
                "property_id": CUSTOM_OPTION, "property_name": "Size", "scale_id": None,
                "value_ids": [], "values": [r["name"]]}] if named else []}

        varies = [CUSTOM_OPTION] if named else []
        inventory = {"products": [product(r) for r in rows], "price_on_property": varies,
                     "quantity_on_property": varies, "sku_on_property": varies,
                     "readiness_state_on_property": []}
    return title, images, fields, inventory, []


# ----------------------------------------------------------------------------
# delete
# ----------------------------------------------------------------------------

def cmd_delete(args):
    if not os.path.exists(DELETE_CSV):
        write_csv(DELETE_CSV, ["listing_id", "note"], [])
        sys.exit("Made an empty delete_listings.csv. Put one listing_id per row, then run this again.\n"
                 "Tip: to hide a listing without losing it, set its state to inactive in "
                 "listings.csv and use apply instead.")
    snap = {}
    if os.path.exists(SNAPSHOT_FILE):
        with open(SNAPSHOT_FILE, encoding="utf-8") as f:
            snap = json.load(f)
    ids, problems = [], []
    for r in read_csv(DELETE_CSV):
        lid = str(r.get("listing_id", "")).strip()
        if not lid:
            continue
        if not lid.isdigit():
            problems.append(f"'{lid}' is not a listing id")
        elif lid in ids:
            continue
        else:
            ids.append(lid)
    if not ids:
        sys.exit("delete_listings.csv has no listing ids.")

    print(f"{len(ids)} listing(s) will be PERMANENTLY deleted from Etsy:")
    for lid in ids:
        l = snap.get("listings", {}).get(lid)
        label = f"{l['title'][:60]!r} ({l.get('state')})" if l else "(not in last export - title unknown)"
        print(f"  - {lid} {label}")
    for p in problems:
        print("  skipped: " + p)
    print("\nDeleted listings can't be restored on Etsy. Their details stay in backups/ "
          f"for {KEEP_BACKUPS_DAYS} days if you need to recreate them.")
    if not args.go:
        print("\nThis was a dry run. Nothing was deleted.\n"
              "To delete them, run:  python etsy_bulk.py delete --go")
        return len(ids)
    answer = getattr(args, "confirmation", None)
    if answer is None:
        answer = input(f"\nType DELETE {len(ids)} to confirm: ").strip()
    if answer != f"DELETE {len(ids)}":
        sys.exit("Not confirmed. Nothing was deleted.")

    etsy = Etsy(load_config())
    log_path, logf, log = open_log("delete")
    ok = fail = 0
    gone = []
    for i, lid in enumerate(ids, 1):
        progress(i, len(ids))
        try:
            etsy.call("DELETE", f"/listings/{lid}")
            log.writerow([lid, "delete", "ok", snap.get("listings", {}).get(lid, {}).get("title", "")])
            gone.append(lid)
            ok += 1
        except EtsyError as e:
            log.writerow([lid, "delete", "FAILED", log_detail(e)])
            print(f"  ! {lid}: {e}")
            fail += 1
    logf.close()
    remove_from_downloaded_shop(gone)
    print(f"\nDeleted {ok}, failed {fail}. Log: {os.path.relpath(log_path, HERE)}")
    return {"deleted": ok, "deleted_ids": gone, "failed": fail,
            "log": os.path.relpath(log_path, HERE)}


def run_safely(fn, args):
    """Run a command, turning any failure into a plain-English message (SystemExit)."""
    try:
        return fn(args)
    except KeyboardInterrupt:
        sys.exit("\nStopped. Anything already sent to Etsy is recorded in the logs folder.")
    except EtsyError as e:
        sys.exit(f"\nStopped: {e}.")
    except Exception:
        # Unexpected problem (e.g. Etsy replied in a format this tool doesn't know yet).
        import traceback
        os.makedirs(LOG_DIR, exist_ok=True)
        path = os.path.join(LOG_DIR, f"error_{datetime.now():%Y-%m-%d_%H%M%S}.txt")
        with open(path, "w", encoding="utf-8") as f:
            traceback.print_exc(file=f)
        sys.exit(f"\nSomething unexpected went wrong and the tool stopped. Anything already "
                 f"sent to Etsy is recorded in the logs folder.\nThe technical details are "
                 f"in {os.path.relpath(path, HERE)}; send that file to whoever maintains this tool.")


# ----------------------------------------------------------------------------
# Double-click menu (used when the tool is started without a command)
# ----------------------------------------------------------------------------
def app_home():
    """Where the packaged app keeps its spreadsheets: easy for the owner to find."""
    return os.path.join(os.path.expanduser("~"), "Documents", "Etsy Bulk Tool")


def ask(prompt):
    try:
        return input(prompt).strip()
    except EOFError:
        return "0"


def yes(prompt):
    return ask(prompt + " Type yes to go ahead, or just press Enter to stop: ").lower() in ("yes", "y")


def open_folder(path):
    import subprocess
    if sys.platform == "win32":
        os.startfile(path)
    elif sys.platform == "darwin":
        subprocess.run(["open", path])
    else:
        subprocess.run(["xdg-open", path])


def setup_keys():
    print("\nTo connect to Etsy, this tool needs your Etsy app's two keys. Find them at\n"
          "https://www.etsy.com/developers/your-apps (see the guide if you haven't made an app yet).\n")
    key = ask("Paste your Keystring and press Enter: ")
    secret = ask("Paste your Shared Secret and press Enter: ")
    if not key or not secret:
        print("Nothing saved. Choose this again when you have both keys.")
        return
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump({"keystring": key, "shared_secret": secret,
                   "redirect_uri": "http://localhost:3003/oauth/redirect"}, f, indent=2)
    print("Saved. Next, sign in to Etsy (option 1).")


def preview_then_send(fn, what):
    """Show what would happen, then ask before doing it."""
    n = run_safely(fn, argparse.Namespace(go=False))
    if n and yes(f"\nSend {'these' if n > 1 else 'this'} {what} to Etsy now?"):
        run_safely(fn, argparse.Namespace(go=True, previewed=True))
    elif n:
        print("OK, nothing was sent.")


MENU = [
    ("1", "Sign in to Etsy (once, or when asked)"),
    ("2", "Download my shop into spreadsheets"),
    ("3", "Send my spreadsheet edits to Etsy (shows them first)"),
    ("4", "Create new listings from new_listings.csv (as drafts)"),
    ("5", "Delete the listings in delete_listings.csv"),
    ("6", "Open the folder with my spreadsheets"),
    ("7", "Change my Etsy app keys"),
    ("0", "Quit"),
]


def menu():
    global MENU_MODE
    MENU_MODE = True
    if getattr(sys, "frozen", False):  # the packaged app
        set_workdir(app_home())
    os.makedirs(HERE, exist_ok=True)
    print("Etsy Bulk Tool\n==============")
    print(f"Your spreadsheets, backups and logs are in:\n  {HERE}")
    if not os.path.exists(CONFIG_FILE):
        print("\nFirst time here? Let's set up your Etsy keys.")
        setup_keys()
    actions = {
        "1": lambda: run_safely(cmd_auth, argparse.Namespace()),
        "2": lambda: run_safely(cmd_export, argparse.Namespace()),
        "3": lambda: preview_then_send(cmd_apply, "change(s)"),
        "4": lambda: preview_then_send(cmd_create, "new draft listing(s)"),
        "5": lambda: run_safely(cmd_delete, argparse.Namespace(go=True)),
        "6": lambda: open_folder(HERE),
        "7": setup_keys,
    }
    while True:
        print("\nWhat would you like to do?")
        for k, label in MENU:
            print(f"  {k}  {label}")
        choice = ask("\nType a number and press Enter: ")
        if choice == "0":
            return
        if choice not in actions:
            print("Please type one of the numbers shown.")
            continue
        print()
        try:
            actions[choice]()
        except SystemExit as e:
            if isinstance(e.code, str):
                print(e.code.strip())
        print("\n" + "-" * 60)


def main():
    for stream in (sys.stdout, sys.stderr):  # never crash on an emoji in a title
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass
    if len(sys.argv) == 1:
        return menu()
    ap = argparse.ArgumentParser(description="Bulk edit and create Etsy listings from spreadsheets. "
                                             "Run with no command for a simple menu.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("auth", help="sign in to Etsy").set_defaults(fn=cmd_auth)
    e = sub.add_parser("export", help="download all listings to CSV (keeps edits you haven't sent)")
    e.add_argument("--discard", action="store_true", help="throw away edits you haven't sent")
    e.set_defaults(fn=cmd_export)
    a = sub.add_parser("apply", help="send spreadsheet edits to Etsy")
    a.add_argument("--go", action="store_true", help="actually make the changes")
    a.set_defaults(fn=cmd_apply)
    c = sub.add_parser("create", help="create new draft listings from new_listings.csv")
    c.add_argument("--go", action="store_true", help="actually create them")
    c.set_defaults(fn=cmd_create)
    d = sub.add_parser("delete", help="permanently delete listings in delete_listings.csv")
    d.add_argument("--go", action="store_true", help="actually delete them")
    d.set_defaults(fn=cmd_delete)
    args = ap.parse_args()
    run_safely(args.fn, args)


if __name__ == "__main__":
    main()
