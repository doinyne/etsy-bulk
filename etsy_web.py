#!/usr/bin/env python3
"""
The desktop interface for the Etsy bulk tool: a 1990s-style desktop in your browser.

    python etsy_web.py            # your real shop (same files as etsy_bulk.py)
    python etsy_web.py --demo     # a pretend 447-listing shop to play with

It runs a small web server on this computer only (127.0.0.1) and opens your
browser. To use it from a phone, it can also run on a server behind an https
proxy with a password: see `--public-host` and `--password-file`, and
tools/gcp/ for a ready-made Google Cloud setup. Edits you make are written to the same listings.csv / variations.csv
the command line uses, and sending goes through the same checks and safety
rules (dry run first, never overwrite newer changes, everything logged).
"""
import argparse
import base64
import contextlib
import getpass
import hashlib
import html
import json
import mimetypes
import os
import re
import secrets
import shutil
import socket
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.cookies import CookieError, SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, unquote, urlparse

import etsy_bulk as eb
import etsy_ai
import etsy_bugs
import etsy_library as library

OPEN_BROWSER = webbrowser.open  # kept before demo mode swaps in the pretend Etsy sign-in
ROOT = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(ROOT, "web")
LISTING_FIELDS = set(eb.EDITABLE)
VARIATION_FIELDS = {"price", "quantity", "sku", "is_enabled"}
MAX_UPLOAD = 25 * 1024 * 1024
PHOTO_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif", ".webp": "image/webp"}

# Logging in, when BatchwiseLab runs on a server (see --password-file)
SESSION_COOKIE = "leopardos_session"  # the old name: changing it would log everyone off
# The only files anyone can see without logging on.
PUBLIC_FILES = {"/privacy": "/privacy.html", "/terms": "/terms.html", "/logo.svg": "/logo.svg", "/wordmark.svg": "/wordmark.svg",
                "/apple-touch-icon.png": "/apple-touch-icon.png", "/home": "/home.html",
                **{f"/fonts/{n}": f"/fonts/{n}" for n in ("fonts.css", "montserrat.woff2", "crimson-text-400.woff2",
                                                          "crimson-text-600.woff2", "montserrat-OFL.txt", "crimson-text-OFL.txt")}}
# Change this with the date in web/terms.html when the terms change in a way that matters: everyone is asked again.
TERMS_VERSION = "2026-12-17"
ETSY_NOTICE = ("The term 'Etsy' is a trademark of Etsy, Inc. This Application uses Etsy's API, "
               "but is not endorsed or certified by Etsy.")  # Etsy's own words: don't change them
SESSION_SECONDS = 30 * 24 * 3600   # stay logged in on a phone for 30 days
MAX_FAILURES = 5                    # wrong passwords from one address...
LOCKOUT_SECONDS = 15 * 60           # ...within this time lock it out for a while
PBKDF2_ROUNDS = 310_000


def hash_password(password, salt=None, rounds=PBKDF2_ROUNDS):
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, rounds)
    return {"salt": salt.hex(), "rounds": rounds, "hash": digest.hex()}


def password_matches(stored, password):
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(stored["salt"]), int(stored["rounds"]))
    return secrets.compare_digest(digest.hex(), stored["hash"])


class Busy(Exception):
    pass


class Problem(Exception):
    """A request the user needs to fix: answered with 400 and a plain message."""


# ----------------------------------------------------------------------------
# Background jobs (download, send, create, delete, sign-in)
# ----------------------------------------------------------------------------
class Lines:
    """A stand-in for stdout that collects what the commands print."""

    def __init__(self, job):
        self.job, self.partial = job, ""

    def write(self, text):
        self.partial += text
        *done, self.partial = self.partial.split("\n")
        self.job.lines.extend(done)
        return len(text)

    def flush(self):
        pass


class Job:
    def __init__(self, kind, fn, after=None):
        self.id = secrets.token_hex(4)
        self.kind, self.fn, self.after = kind, fn, after
        self.status, self.lines, self.result, self.error = "running", [], None, None
        self.done, self.total = 0, 0
        self.started, self.finished = time.time(), None

    def progress(self, done, total):
        self.done, self.total = done, total

    def run(self):
        out = Lines(self)
        eb.progress = self.progress
        try:
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                self.result = eb.run_safely(lambda _: self.fn(), None)
            self.status = "done"
        except SystemExit as e:
            msg = str(e.code).strip() if e.code not in (None, 0) else ""
            self.status, self.error = ("failed", msg) if msg else ("done", None)
        finally:
            if out.partial:
                self.lines.append(out.partial)
            eb.progress = lambda done, total: None
            self.finished = time.time()
            if self.after:
                self.after()

    def summary(self):
        return {"id": self.id, "kind": self.kind, "status": self.status,
                "done": self.done, "total": self.total, "lines": self.lines[-400:],
                "result": self.result, "error": self.error,
                "seconds": round((self.finished or time.time()) - self.started, 1)}


# ----------------------------------------------------------------------------
# The app: everything the API can do
# ----------------------------------------------------------------------------
class App:
    def __init__(self, demo=False, save_demo=None, password=None, public_host=None, state_file=None):
        self.demo, self.save_demo = demo, save_demo
        self.token = secrets.token_urlsafe(24)
        self.lock = eb.FILES_LOCK  # so nothing is read while a download is swapped in
        self.job = None
        self.server = None
        self.library = library.Library(hosted=bool(public_host))
        self.studio = etsy_ai.Studio(self.library, hosted=bool(password or public_host), demo=demo)
        self.setup, self.setup_lock = None, threading.Lock()  # see shop_setup
        self.bugs = etsy_bugs.Bugs(lambda: eb.HERE)
        # on a server: the password (salted hash), the web address it's reached by,
        # who is logged in (session id -> expiry) and recent wrong passwords per address
        self.password, self.public_host = password, (public_host or "").lower() or None
        self.sessions, self.failures = {}, {}
        self.state_file = state_file if password else None
        self._load_logins()

    # -- logging in (only when a password is set) ------------------------------
    @staticmethod
    def _key(sid):
        # only a fingerprint is kept, so the saved file can't be used to log on
        return hashlib.sha256((sid or "").encode()).hexdigest()

    def _load_logins(self):
        """Stay logged on (and keep open pages working) when the server restarts."""
        if not self.state_file:
            return
        try:
            with open(self.state_file, encoding="utf-8") as f:
                saved = json.load(f)
            if saved["password"] != self.password["hash"]:
                return  # the password was changed: everyone logs on again
            now = time.time()
            self.sessions = {k: float(v) for k, v in saved["sessions"].items() if float(v) > now}
            self.token = str(saved["token"])
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            pass  # no file yet, or unreadable: start fresh

    def _save_logins(self):
        if not self.state_file:
            return
        tmp = self.state_file + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({"password": self.password["hash"], "token": self.token, "sessions": self.sessions}, f)
        os.replace(tmp, self.state_file)

    def log_in(self, address, password):
        """Returns (session id, None) or (None, "wrong" / "locked")."""
        now = time.time()
        with self.lock:
            if len(self.failures) > 10000:
                self.failures.clear()
            recent = [t for t in self.failures.get(address, []) if now - t < LOCKOUT_SECONDS]
            self.failures[address] = recent
            if len(recent) >= MAX_FAILURES:
                return None, "locked"
        if not password_matches(self.password, password):
            with self.lock:
                self.failures.setdefault(address, []).append(now)
            return None, "wrong"
        sid = secrets.token_urlsafe(32)
        with self.lock:
            self.failures.pop(address, None)
            self.sessions = {k: v for k, v in self.sessions.items() if v > now}
            self.sessions[self._key(sid)] = now + SESSION_SECONDS
            self._save_logins()
        return sid, None

    def session_ok(self, sid):
        with self.lock:
            expires = self.sessions.get(self._key(sid))
            if expires and expires > time.time():
                return True
            self.sessions.pop(self._key(sid), None)
            return False

    def log_out(self, sid):
        with self.lock:
            if self.sessions.pop(self._key(sid), None):
                self._save_logins()

    # -- terms of use ---------------------------------------------------------
    @staticmethod
    def _terms():
        try:
            with open(os.path.join(eb.HERE, "terms.json"), encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return {}  # none yet, or unreadable: ask again

    def terms_ok(self, who):
        record = self._terms().get(who)
        return isinstance(record, dict) and record.get("version") == TERMS_VERSION

    def accept_terms(self, who, body):
        if body.get("version") != TERMS_VERSION:
            raise Problem("The terms have just changed. Refresh the page to read the new ones.")
        with self.lock:
            path = os.path.join(eb.HERE, "terms.json")
            accepted = {**self._terms(), who: {"version": TERMS_VERSION, "accepted": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}}
            with open(path + ".tmp", "w", encoding="utf-8") as f:
                json.dump(accepted, f, indent=1)
            os.replace(path + ".tmp", path)
        return {"ok": True}

    # -- jobs ----------------------------------------------------------------
    def start(self, kind, fn):
        with self.lock:
            if self.job and self.job.status == "running":
                raise Busy(f"Please wait: still busy with '{self.job.kind}'.")
            self.job = Job(kind, fn, after=self.save_demo)
            threading.Thread(target=self.job.run, daemon=True).start()
            return self.job.summary()

    def busy(self):
        if self.job and self.job.status == "running":
            raise Busy(f"Please wait: still busy with '{self.job.kind}'.")

    # -- reading -------------------------------------------------------------
    def snapshot(self):
        return eb.load_snapshot()

    @staticmethod
    def freshness(snap):
        """due: time to fetch a fresh copy. stale: too old to show (Etsy's 6-hour rule)."""
        age = eb.snapshot_age(snap) if snap else 0
        return {"due": age >= eb.REFRESH_AFTER, "stale": age >= eb.MAX_AGE}

    def state(self):
        with self.lock:
            return self._shop_state()

    def _shop_state(self):
        snap = self.snapshot()
        configured = os.path.exists(eb.CONFIG_FILE)
        pending = problems = 0
        if snap and os.path.exists(eb.LISTINGS_CSV):
            with self.lock:
                lc, ic, probs = eb.plan_changes(snap)
                photos, photo_probs = eb.plan_photos(snap)
                held = {c["listing_id"] for c in eb.find_conflicts(snap)}
            pending = len(set(lc) | set(ic) | set(photos) | held)
            problems = len(probs) + len(photo_probs)
        return {
            "demo": self.demo, "configured": configured, "hosted": bool(self.password),
            "signed_in": os.path.exists(eb.TOKEN_FILE),
            "shop_name": snap.get("shop_name") or ("TheLeopardsPrints" if self.demo else None),
            "exported_at": snap.get("exported_at"), **self.freshness(snap),
            "listing_count": len(snap.get("listings", {})),
            "pending_listings": pending, "problems": problems,
            "folder": eb.HERE,
            "job": self.job.summary() if self.job else None,
        }

    def listings(self):
        with self.lock:
            return self._listings()

    def _listings(self):
        snap = self.snapshot()
        if not snap or not os.path.exists(eb.LISTINGS_CSV):
            return {"listings": [], "sections": [], "exported_at": None, "due": False, "stale": False}
        fresh = self.freshness(snap)
        if fresh["stale"]:
            return {"listings": [], "sections": [], "exported_at": snap.get("exported_at"), **fresh}
        secmap = {int(k): v for k, v in snap["sections"].items()}
        with self.lock:
            rows = eb.read_csv(eb.LISTINGS_CSV)
            vrows = eb.read_csv(eb.VARIATIONS_CSV) if os.path.exists(eb.VARIATIONS_CSV) else []
            lc, ic, problems = eb.plan_changes(snap)
            new_photos = eb.load_new_photos()
            problems += eb.plan_photos(snap)[1]
            held = {c["listing_id"] for c in eb.find_conflicts(snap)}
        variations = {}
        for v in vrows:
            variations.setdefault(v["listing_id"], []).append({
                "variation": v["variation"], "sku": v["sku"], "price": v["price"],
                "quantity": v["quantity"], "is_enabled": eb.norm_bool(v["is_enabled"])})
        probs = {}
        for p in problems:
            m = re.match(r"(\d+)", p)
            if m:
                probs.setdefault(m.group(1), []).append(p[len(m.group(1)):].lstrip(" :"))
        out = []
        for r in rows:
            lid = r["listing_id"]
            old = snap["listings"].get(lid)
            orig = eb.listing_row(old, secmap) if old else {}
            out.append({
                "listing_id": lid, "url": r.get("url", ""), "state": r.get("state", ""),
                "title": r.get("title", ""), "description": r.get("description", ""),
                "tags": eb.norm_list(r.get("tags")), "materials": eb.norm_list(r.get("materials")),
                "section": r.get("section", ""),
                "should_auto_renew": eb.norm_bool(r.get("should_auto_renew")),
                "shipping_profile_id": r.get("shipping_profile_id", ""),
                "type": r.get("type", ""), "taxonomy_id": r.get("taxonomy_id", ""),
                "who_made": r.get("who_made", ""), "when_made": r.get("when_made", ""),
                "variations": variations.get(lid, []),
                "original_state": orig.get("state", ""),
                "new_photos": new_photos.get(lid, []),
                "changed": lid in lc or lid in ic or lid in new_photos or lid in held, "problems": probs.get(lid, []),
            })
        return {"listings": out, "sections": sorted(secmap.values()),
                "exported_at": snap.get("exported_at"), **fresh}

    def review(self):
        with self.lock:
            return self._review()

    def _review(self):
        snap = self.snapshot()
        stale = self.freshness(snap)["stale"]
        if not snap or stale:
            return {"listings": [], "problems": [], "stale": stale,
                    "counts": {"listings": 0, "changes": 0, "problems": 0}}
        secmap = {int(k): v for k, v in snap["sections"].items()}
        with self.lock:
            lc, ic, problems = eb.plan_changes(snap)
            photos, photo_problems = eb.plan_photos(snap)
            problems += photo_problems
        groups = {}

        def group(lid):
            if lid not in groups:
                groups[lid] = {"listing_id": lid, "title": snap["listings"][lid]["title"],
                               "changes": []}
            return groups[lid]

        activations = 0
        for lid, ch in lc.items():
            before = eb.listing_row(snap["listings"][lid], secmap)
            for k, v in ch.items():
                f = eb.change_field(k)
                new = (secmap.get(v) or "") if f == "section" else v
                if f == "state" and v == "active":
                    activations += 1
                group(lid)["changes"].append({
                    "kind": "detail", "field": f, "label": eb.LABELS[f],
                    "old": shown_value(before[f]), "new": shown_value(new)})
        for lid, vs in ic.items():
            inv = snap["inventories"][lid]
            for key, ch in vs.items():
                p = next(p for p in eb.live_products(inv) if eb.variation_key(p) == key)
                o = eb.first_offering(p)
                old = {"price": f"{eb.money(o['price']):.2f}", "quantity": o["quantity"],
                       "sku": p.get("sku") or "", "is_enabled": bool(o["is_enabled"])}
                for f, v in ch.items():
                    group(lid)["changes"].append({
                        "kind": "variation", "variation": key, "field": f, "label": eb.LABELS[f],
                        "old": shown_value(old[f]),
                        "new": shown_value(f"{v:.2f}" if f == "price" else v)})
        for lid, paths in photos.items():
            names = ", ".join(os.path.basename(p) for p in paths)
            group(lid)["changes"].append({"kind": "photos", "field": "photos", "label": "new photos",
                                          "old": "", "new": names})
        plist = []
        held = {eb.conflict_text(c): c for c in eb.find_conflicts(snap)}
        for p in problems:
            m = re.match(r"(\d+)", p)
            lid = m.group(1) if m else ""
            plist.append({"listing_id": lid,
                          "title": snap["listings"].get(lid, {}).get("title", ""),
                          "message": p[len(lid):].lstrip(" :") if lid else p,
                          "conflict": held.get(p) and {k: held[p][k] for k in ("listing_id", "variation", "field")}})
        changes = sum(len(g["changes"]) for g in groups.values())
        return {"listings": list(groups.values()), "problems": plist, "stale": False,
                "activations": activations,
                "counts": {"listings": len(groups), "changes": changes, "problems": len(plist)}}

    def history(self):
        entries = []
        if os.path.isdir(eb.LOG_DIR):
            for name in os.listdir(eb.LOG_DIR):
                m = re.match(r"(apply|create|delete|error)_(\d{4}-\d\d-\d\d)_(\d\d)(\d\d)(\d\d)\.(csv|txt)$", name)
                if not m:
                    continue
                kind, day, hh, mm, ss, ext = m.groups()
                e = {"name": name, "kind": kind, "time": f"{day} {hh}:{mm}:{ss}"}
                if ext == "csv":
                    rows = eb.read_csv(os.path.join(eb.LOG_DIR, name))
                    e.update(rows=len(rows),
                             ok=sum(r["result"] == "ok" for r in rows),
                             failed=sum(r["result"] == "FAILED" for r in rows),
                             already=sum(r["result"] == "already done" for r in rows))
                entries.append(e)
        backups = []
        if os.path.isdir(eb.BACKUP_DIR):
            for name in os.listdir(eb.BACKUP_DIR):
                m = re.match(r"export_(\d{4}-\d\d-\d\d)_(\d\d)(\d\d)(\d\d)\.json$", name)
                if m:
                    day, hh, mm, ss = m.groups()
                    size = os.path.getsize(os.path.join(eb.BACKUP_DIR, name))
                    backups.append({"name": name, "time": f"{day} {hh}:{mm}:{ss}", "size": size})
        entries.sort(key=lambda e: e["time"], reverse=True)
        backups.sort(key=lambda e: e["time"], reverse=True)
        return {"logs": entries, "backups": backups}

    def log(self, name):
        if not re.fullmatch(r"[\w.-]+\.(csv|txt)", name):
            raise Problem("No such log.")
        path = os.path.join(eb.LOG_DIR, name)
        if not os.path.exists(path):
            raise Problem("No such log.")
        if name.endswith(".txt"):
            with open(path, encoding="utf-8") as f:
                return {"name": name, "text": f.read()}
        return {"name": name, "rows": eb.read_csv(path)}

    # -- editing -------------------------------------------------------------
    def edit(self, body):
        """Write edits into listings.csv / variations.csv (they become pending changes)."""
        self.busy()
        listings = body.get("listings") or {}
        variations = body.get("variations") or {}
        photos = {str(k): v for k, v in (body.get("photos") or {}).items()}
        for lid, paths in photos.items():
            if lid not in self.snapshot().get("listings", {}):
                raise Problem(f"Listing {lid} isn't in your downloaded shop.")
            if len(paths) > eb.MAX_PHOTOS:
                raise Problem(f"A listing can have at most {eb.MAX_PHOTOS} photos.")
            if not all(re.fullmatch(r"images/[^/\\]+", str(p)) for p in paths):  # only photos added here
                raise Problem("Those photos can't be used. Add them again.")
        with self.lock:
            if not os.path.exists(eb.LISTINGS_CSV):
                raise Problem("Download your shop first.")
            rows = eb.read_csv(eb.LISTINGS_CSV)
            by_id = {r["listing_id"]: r for r in rows}
            for lid, fields in listings.items():
                row = by_id.get(str(lid))
                if row is None:
                    raise Problem(f"Listing {lid} isn't in your downloaded shop.")
                for f, v in fields.items():
                    if f not in LISTING_FIELDS:
                        raise Problem(f"'{f}' can't be edited here.")
                    row[f] = csv_value(v)
            vrows = eb.read_csv(eb.VARIATIONS_CSV) if os.path.exists(eb.VARIATIONS_CSV) else []
            vby = {(r["listing_id"], r["variation"]): r for r in vrows}
            for lid, keyed in variations.items():
                for key, fields in keyed.items():
                    row = vby.get((str(lid), key))
                    if row is None:
                        raise Problem(f"Listing {lid} has no size '{key}'.")
                    for f, v in fields.items():
                        if f not in VARIATION_FIELDS:
                            raise Problem(f"'{f}' can't be edited here.")
                        row[f] = csv_value(v)
            if listings:
                eb.write_csv(eb.LISTINGS_CSV, eb.LISTING_COLS, rows)
            if variations:
                eb.write_csv(eb.VARIATIONS_CSV, eb.VARIATION_COLS, vrows)
            if photos:
                eb.save_new_photos({**eb.load_new_photos(), **photos})
            eb.forget_settled_conflicts(self.snapshot())
        return {"ok": True}

    def discard(self, body):
        """Put edits back to what Etsy has (per the last download). Narrow it with
        listing_id, and with field (a listing field or price/quantity/sku/is_enabled)
        and/or variation (e.g. "Size: A3")."""
        self.busy()
        lid, field, variation = body.get("listing_id"), body.get("field"), body.get("variation")
        lid = str(lid) if lid else None
        if field and field not in LISTING_FIELDS | VARIATION_FIELDS | {"photos"}:
            raise Problem(f"'{field}' can't be discarded here.")
        snap = self.snapshot()
        if not snap:
            raise Problem("Download your shop first.")
        secmap = {int(k): v for k, v in snap["sections"].items()}
        do_listing = variation is None and (not field or field in LISTING_FIELDS)
        do_variations = not field or field in VARIATION_FIELDS
        with self.lock:
            if variation is None and field in (None, "photos"):
                eb.save_new_photos({k: v for k, v in eb.load_new_photos().items() if lid and k != lid})
            if do_listing:
                rows = eb.read_csv(eb.LISTINGS_CSV)
                for r in rows:
                    old = snap["listings"].get(r["listing_id"])
                    if (lid and r["listing_id"] != lid) or not old:
                        continue
                    orig = eb.listing_row(old, secmap)
                    for f in ([field] if field else eb.EDITABLE):
                        r[f] = csv_value(orig[f])
                eb.write_csv(eb.LISTINGS_CSV, eb.LISTING_COLS, rows)
            if do_variations and os.path.exists(eb.VARIATIONS_CSV):
                originals = {}
                for i, l in snap["listings"].items():
                    if i in snap["inventories"] and (not lid or i == lid):
                        for o in eb.variation_rows(l, snap["inventories"][i]):
                            originals[(str(i), o["variation"])] = o
                vrows = eb.read_csv(eb.VARIATIONS_CSV)
                for r in vrows:
                    orig = originals.get((r["listing_id"], r["variation"]))
                    if not orig or (variation is not None and r["variation"] != variation):
                        continue
                    for f in ([field] if field else sorted(VARIATION_FIELDS)):
                        r[f] = csv_value(orig[f])
                eb.write_csv(eb.VARIATIONS_CSV, eb.VARIATION_COLS, vrows)
            eb.forget_settled_conflicts(snap)
        return {"ok": True}

    def settle(self, body):
        """An edit and Etsy both changed the same thing: keep "mine" or "etsy"."""
        self.busy()
        if body.get("keep") not in ("mine", "etsy"):
            raise Problem("Choose which one to keep.")
        which = {k: str(body.get(k) or "") for k in ("listing_id", "variation", "field")}
        if not eb.settle_conflict(which, body["keep"] == "mine"):
            raise Problem("That's already been settled. Refresh to see the latest.")
        return {"ok": True}

    def save_keys(self, body):
        key, secret = (body.get("keystring") or "").strip(), (body.get("shared_secret") or "").strip()
        if not key or not secret:
            raise Problem("Please fill in both the Keystring and the Shared Secret.")
        if self.demo:
            raise Problem("This is the pretend shop: it doesn't need keys.")
        with open(eb.CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump({"keystring": key, "shared_secret": secret,
                       "redirect_uri": "http://localhost:3003/oauth/redirect"}, f, indent=2)
        self.setup = None
        return {"ok": True}

    def upload(self, body):
        name = os.path.basename(body.get("name") or "")
        stem, ext = os.path.splitext(re.sub(r"[^\w.\- ]", "", name).strip() or "photo.jpg")
        if ext.lower() not in PHOTO_TYPES:
            raise Problem("Photos need to be .jpg, .png, .gif or .webp files.")
        try:
            data = base64.b64decode(body.get("data") or "", validate=True)
        except ValueError:
            raise Problem("That photo didn't arrive properly. Try again.")
        if not data or len(data) > MAX_UPLOAD:
            raise Problem("Photos must be under 25 MB.")
        folder = os.path.join(eb.HERE, "images")
        os.makedirs(folder, exist_ok=True)
        final, n = f"{stem}{ext}", 1
        while os.path.exists(os.path.join(folder, final)):
            n += 1
            final = f"{stem}-{n}{ext}"
        with open(os.path.join(folder, final), "wb") as f:
            f.write(data)
        return {"path": f"images/{final}"}

    # -- actions that talk to Etsy (background jobs) ---------------------------
    def refresh(self, body):
        """Fetch the shop again. Edits that haven't been sent are kept unless discard is set.
        With auto (the page noticed the copy is old), do nothing if it's being or been done."""
        kind = "Download my shop"
        with self.lock:
            if body.get("auto") and self.job and self.job.kind == kind and (
                    self.job.status == "running" or not self.freshness(self.snapshot())["due"]):
                return self.job.summary()
            return self.start(kind, lambda: eb.cmd_export(argparse.Namespace(discard=bool(body.get("discard")))))

    def tidy(self):
        """Delete old backups now and every 6 hours, for a server that runs for months."""
        eb.prune_backups()
        timer = threading.Timer(6 * 3600, self.tidy)
        timer.daemon = True
        timer.start()

    def send(self, body):
        return self.start("Send changes to Etsy",
                          lambda: eb.cmd_apply(argparse.Namespace(go=True, previewed=True)))

    def sign_in(self, body):
        if not os.path.exists(eb.CONFIG_FILE):
            raise Problem("Add your Etsy app keys first.")
        self.setup = None  # it might be a different shop
        return self.start("Sign in to Etsy", lambda: eb.cmd_auth(argparse.Namespace()))

    @staticmethod
    def _new_rows(items):
        return [{
            "template_listing_id": str(it.get("template_listing_id") or "").strip(),
            "title": str(it.get("title") or "").strip(),
            "description": str(it.get("description") or ""),
            "tags": csv_value(it.get("tags") or ""),
            "section": str(it.get("section") or ""),
            "images": "|".join(it.get("images") or []),
        } for it in items]

    def check_new(self, body):
        items = body.get("items") or []
        if not items:
            raise Problem("Add at least one new listing.")
        snap = self.snapshot()
        name_to_section = {v.strip().lower(): int(k) for k, v in snap.get("sections", {}).items()}
        todo, bad = eb.check_new_listings(self._new_rows(items), name_to_section)
        return {"ready": len(todo),
                "problems": [{"item": i - 2, "title": t, "messages": m} for i, t, m in bad]}

    def create(self, body):
        self.busy()
        check = self.check_new(body)
        if check["problems"]:
            raise Problem("Some new listings have problems. Fix them first.")
        with self.lock:
            eb.write_csv(eb.NEW_LISTINGS_CSV, eb.NEW_COLS, self._new_rows(body["items"]))
        return self.start("Create draft listings",
                          lambda: eb.cmd_create(argparse.Namespace(go=True, previewed=True)))

    # -- a new listing from scratch ---------------------------------------------
    def ask_etsy(self, fn):
        """Ask Etsy for something small while the page waits (not a background job)."""
        try:
            return fn(eb.Etsy(eb.load_config()))
        except eb.EtsyError as e:
            raise Problem(f"{e}.")

    def shop_setup(self, fresh=False):
        """What a new listing can choose from. Kept for an hour, in memory only."""
        with self.setup_lock:
            if fresh or not self.setup or time.time() - self.setup[0] > 3600:
                self.setup = time.time(), self.ask_etsy(lambda etsy: etsy.setup())
            return {**self.setup[1], "when_made": eb.when_made_choices()}

    def _scratch(self, body):
        item = body.get("item")
        if not isinstance(item, dict):
            raise Problem("Nothing to make.")
        item["images"] = [p for p in item.get("images") or []
                          if re.fullmatch(r"images/[^/\\]+", str(p))]  # only photos added here
        sections = {v.strip().lower(): int(k) for k, v in self.snapshot().get("sections", {}).items()}
        return eb.scratch_listing(item, self.shop_setup(), sections)

    def check_scratch(self, body):
        return {"problems": self._scratch(body)[-1]}

    def create_scratch(self, body):
        self.busy()
        title, images, fields, inventory, problems = self._scratch(body)
        if problems:
            raise Problem("This listing has problems. Fix them first.")
        return self.start("Create draft listings",
                          lambda: eb.create_drafts([(title, images, lambda etsy: (fields, inventory))]))

    # -- photos for a preview --------------------------------------------------
    def photos(self, listing_id):
        if listing_id not in self.snapshot().get("listings", {}):
            raise Problem("That listing isn't in your downloaded shop.")
        out = []
        for i in self.ask_etsy(lambda etsy: etsy.images(listing_id)):
            photo = {"small": i.get("url_170x135") or "", "big": i.get("url_570xN") or "", "alt": i.get("alt_text") or ""}
            if all(self._photo_ok(photo[k]) for k in ("small", "big")):
                out.append(photo)
        return {"photos": out}

    def _photo_ok(self, url):
        """Only ever show pictures from Etsy's own picture server."""
        if self.demo and url.startswith(("data:image/svg+xml,", "/photos/")):
            return True
        u = urlparse(url)
        return u.scheme == "https" and (u.hostname or "").endswith(".etsystatic.com")

    def delete(self, body):
        ids = [str(i) for i in body.get("ids") or [] if str(i).isdigit()]
        if not ids:
            raise Problem("Choose at least one listing to delete.")
        if (body.get("confirmation") or "").strip() != f"DELETE {len(ids)}":
            raise Problem(f"To confirm, type DELETE {len(ids)} exactly.")
        self.busy()
        with self.lock:
            eb.write_csv(eb.DELETE_CSV, ["listing_id", "note"],
                         [{"listing_id": i, "note": ""} for i in ids])
        return self.start("Delete listings", lambda: eb.cmd_delete(
            argparse.Namespace(go=True, confirmation=f"DELETE {len(ids)}")))

    def quit(self, body):
        """Shut Down from the desktop: stop the helper program."""
        self.busy()
        if self.server:
            threading.Timer(0.3, self.server.shutdown).start()
        return {"ok": True}

    def open_folder(self, body):
        eb.open_folder(eb.HERE)
        return {"ok": True}


def csv_value(v):
    if isinstance(v, bool):
        return "True" if v else "False"
    if isinstance(v, list):
        return ", ".join(str(x).strip() for x in v if str(x).strip())
    return "" if v is None else str(v)


def shown_value(v):
    if isinstance(v, bool):
        return "yes" if v else "no"
    if isinstance(v, list):
        return ", ".join(map(str, v))
    return "" if v is None else str(v)


# ----------------------------------------------------------------------------
# HTTP
# ----------------------------------------------------------------------------
def login_page(message=""):
    note = f'<p class="msg" role="alert">{html.escape(message, quote=False)}</p>' if message else ""
    return f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="BatchwiseLab">
<meta name="theme-color" content="#FFF1E5">
<link rel="icon" href="/logo.svg?v=2" type="image/svg+xml">
<link rel="apple-touch-icon" href="/apple-touch-icon.png?v=2">
<link rel="stylesheet" href="/fonts/fonts.css">
<title>Log on to BatchwiseLab</title>
<style>
  :root {{ --paper: #FFF1E5; --ink: #33302E; --ink-2: #66605C; --rule: #D9CCC0; --rule-strong: #33302E; --green: #0F4027; --bad: #B3261E;
    --edge: clamp(20px, 4vw, 56px); }}
  * {{ box-sizing: border-box; }}
  html, body {{ margin: 0; }}
  body {{ min-height: 100vh; display: flex; flex-direction: column; background: var(--paper); color: var(--ink);
    font: 16px/1.6 Montserrat, system-ui, sans-serif;
    padding: env(safe-area-inset-top) env(safe-area-inset-right) env(safe-area-inset-bottom) env(safe-area-inset-left); }}
  header {{ padding: 22px var(--edge); }}
  .word {{ font-weight: 700; font-size: 20px; letter-spacing: -0.02em; text-decoration: none; color: var(--ink); }}
  .word b {{ color: var(--green); }}
  main {{ flex: 1; display: grid; grid-template-columns: 1fr 2fr; gap: 56px; padding: 96px var(--edge); }}
  .label {{ font-weight: 600; font-size: 14px; margin: 0; max-width: 34ch; }}
  .label span {{ display: block; color: var(--ink-2); font-weight: 400; margin-top: 4px; max-width: 30ch; }}
  form {{ width: min(420px, 100%); display: flex; flex-direction: column; gap: 10px; }}
  h1 {{ font-family: "Crimson Text", Georgia, serif; font-weight: 600; font-size: clamp(40px, 5vw, 56px); line-height: 1.05; letter-spacing: -0.01em; margin: 0 0 22px; }}
  p {{ margin: 0; }}
  .msg {{ color: var(--bad); font-weight: 600; margin-bottom: 8px; }}
  label {{ font-weight: 600; font-size: 14px; }}
  input {{ font: inherit; font-size: 16px; padding: 13px 14px; border: 1px solid #A39A91; border-radius: 0; background: #FFF9F3; color: var(--ink); }}
  input:focus {{ outline: 2px solid var(--green); outline-offset: 2px; }}
  button {{ font: inherit; font-weight: 600; font-size: 15px; min-height: 50px; margin-top: 18px; border: 0; border-radius: 0; background: var(--green); color: var(--paper); cursor: pointer; }}
  button:hover {{ background: #0A2E1C; }}
  button:focus-visible, a:focus-visible {{ outline: 2px solid var(--green); outline-offset: 4px; }}
  .user {{ position: absolute; left: -9999px; }}
  a {{ color: var(--ink); }}
  .back {{ margin-top: 28px; font-size: 14px; font-weight: 600; }}
  footer {{ display: grid; grid-template-columns: 1fr 2fr; gap: 16px 56px; padding: 32px var(--edge) 40px; font-size: 13px; color: var(--ink-2); }}
  footer .fl {{ display: flex; flex-wrap: wrap; gap: 8px 28px; font-weight: 600; }}
  footer .fl a {{ text-decoration: none; }}
  @media (max-width: 900px) {{ main, footer {{ grid-template-columns: 1fr; gap: 28px; }} main {{ padding-top: 48px; padding-bottom: 56px; }} }}
</style></head>
<body>
<header><a class="word" href="/">BatchwiseLab</a></header>
<main>
  <p class="label">Early access.<span>Ask us for a password if you'd like to try it.</span></p>
  <form method="post" action="/login">
    <h1>Log on.</h1>{note}
    <input class="user" name="username" value="leopardos" autocomplete="username" tabindex="-1" aria-hidden="true">
    <label for="pw">Password</label>
    <input id="pw" type="password" name="password" autocomplete="current-password" required autofocus>
    <button type="submit">Log on</button>
    <a class="back" href="/">Back to the front page</a>
  </form>
</main>
<footer>
  <div class="fl"><a href="/terms">Terms.</a> <a href="/privacy">Privacy.</a></div>
  <p>{ETSY_NOTICE}</p>
</div></body></html>""".encode()


def make_handler(app, port_holder):
    routes_get = {
        "/api/listings": lambda q: app.listings(),
        "/api/review": lambda q: app.review(),
        "/api/history": lambda q: app.history(),
        "/api/job": lambda q: {"job": app.job.summary() if app.job else None},
        "/api/library": lambda q: app.library.list(),
        "/api/ai": lambda q: app.studio.status(),
    }
    routes_post = {
        "/api/edits": app.edit, "/api/discard": app.discard, "/api/settle": app.settle, "/api/keys": app.save_keys,
        "/api/upload": app.upload, "/api/refresh": app.refresh, "/api/send": app.send,
        "/api/signin": app.sign_in, "/api/check-new": app.check_new, "/api/create": app.create,
        "/api/check-scratch": app.check_scratch, "/api/create-scratch": app.create_scratch,
        "/api/delete": app.delete, "/api/open-folder": app.open_folder, "/api/quit": app.quit,
        "/api/library/text": app.library.write_text, "/api/library/rename": app.library.rename,
        "/api/library/delete": app.library.delete,
        "/api/ai/connect": app.studio.connect, "/api/ai/disconnect": app.studio.disconnect, "/api/ai/make": app.studio.make,
        "/api/ai/improve": app.studio.improve,
        "/api/ai/keep": app.studio.keep, "/api/ai/discard": app.studio.discard,
        "/api/bug": app.bugs.report,
    }

    class Handler(BaseHTTPRequestHandler):
        server_version = "BatchwiseLab"

        def log_message(self, *a):
            pass

        def _send(self, status, body, ctype="application/json; charset=utf-8", headers=()):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            for name, value in headers:
                self.send_header(name, value)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _host_ok(self):
            # Only answer requests addressed to this computer (blocks DNS rebinding).
            host = (self.headers.get("Host") or "").lower()
            if app.public_host and host == app.public_host:
                return True
            return host in (f"127.0.0.1:{port_holder[0]}", f"localhost:{port_holder[0]}")

        # -- logging in (only when a password is set) --
        def _sid(self):
            jar = SimpleCookie()
            try:
                jar.load(self.headers.get("Cookie") or "")
            except CookieError:
                return ""
            morsel = jar.get(SESSION_COOKIE)
            return morsel.value if morsel else ""

        def _who(self):
            """Who accepts the terms: this log-on, or whoever uses this computer."""
            return app._key(self._sid()) if app.password else "this computer"

        def _state(self):
            return {**app.state(), "terms_version": TERMS_VERSION, "terms_accepted": app.terms_ok(self._who())}

        def _signed_in(self):
            return not app.password or app.session_ok(self._sid())

        def _address(self):
            # behind the https proxy every request comes from 127.0.0.1; the proxy
            # passes on the real address (and replaces any the visitor sent)
            forwarded = self.headers.get("X-Forwarded-For")
            if app.public_host and forwarded:
                return forwarded.split(",")[-1].strip()
            return self.client_address[0]

        def _cookie(self, value, max_age):
            secure = "; Secure" if app.public_host else ""
            return ("Set-Cookie", f"{SESSION_COOKIE}={value}; Path=/; HttpOnly; SameSite=Lax; Max-Age={max_age}{secure}")

        def _redirect(self, where, headers=()):
            self._send(303, b"", "text/plain", headers=[("Location", where), *headers])

        def _login(self):
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            if n > 4096:
                return self._send(413, b"Too big.", "text/plain")
            form = parse_qs(self.rfile.read(n).decode("utf-8", "replace"))
            sid, why = app.log_in(self._address(), (form.get("password") or [""])[0])
            if sid:
                return self._redirect("/", [self._cookie(sid, SESSION_SECONDS)])
            if why == "locked":
                return self._send(429, login_page("Too many wrong passwords. Wait 15 minutes, then try again."),
                                  "text/html; charset=utf-8")
            time.sleep(1)  # slow down guessing
            self._send(401, login_page("That password isn't right. Try again."), "text/html; charset=utf-8")

        def _log_out(self):
            app.log_out(self._sid())
            self._send(200, {"ok": True}, headers=[self._cookie("", 0)])

        def _api_ok(self):
            return secrets.compare_digest(self.headers.get("X-Token") or "", app.token)

        def _run(self, fn, *args):
            try:
                self._send(200, fn(*args))
            except Busy as e:
                self._send(409, {"error": str(e)})
            except library.TooBig as e:
                self._send(413, {"error": str(e)})
            except (Problem, library.LibraryProblem, etsy_bugs.BugProblem) as e:
                self._send(400, {"error": str(e)})
            except SystemExit as e:
                self._send(400, {"error": str(e.code).strip()})
            except Exception as e:  # keep the desktop alive, but say what happened
                self._send(500, {"error": f"Something unexpected went wrong: {e!r}"})

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "forbidden"})
            path = unquote(urlparse(self.path).path)
            if path in PUBLIC_FILES:  # open to everyone, logged on or not
                return self._static(PUBLIC_FILES[path])
            if path == "/login":  # from the front page's buttons
                if not app.password or self._signed_in():
                    return self._redirect("/")  # nothing to log on to, or already logged on
                return self._send(200, login_page(), "text/html; charset=utf-8")
            if not self._signed_in():
                if path.startswith("/api/"):
                    return self._send(401, {"error": "Please log on again."})
                if path == "/":  # visitors to the website see what it is first
                    return self._static("/home.html")
                return self._redirect("/login")
            if path.startswith("/api/"):
                if not self._api_ok():
                    return self._send(403, {"error": "forbidden"})
                if path.startswith("/api/log/"):
                    return self._run(app.log, path[len("/api/log/"):])
                query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
                if path == "/api/state":
                    return self._run(self._state)
                if path == "/api/photos":
                    return self._run(app.photos, query.get("id"))
                if path == "/api/new-photo":  # one added here, that Etsy doesn't have yet
                    return self._uploaded_photo(query.get("name") or "")
                if path == "/api/shop-setup":
                    return self._run(app.shop_setup, "fresh" in query)
                if path in routes_get:
                    return self._run(routes_get[path], None)
                return self._send(404, {"error": "not found"})
            if path.startswith("/library/"):
                return self._library_file(path)
            if path.startswith("/studio/"):
                return self._studio_picture(path[len("/studio/"):])
            if path.startswith("/photos/") and app.demo:
                return self._uploaded_photo(path[len("/photos/"):])
            self._static(path)

        def do_POST(self):
            if not self._host_ok():
                return self._send(403, {"error": "forbidden"})
            path = urlparse(self.path).path
            if app.password and path == "/login":
                return self._login()
            if not self._signed_in():
                return self._send(401, {"error": "Please log on again."})
            if not self._api_ok():
                return self._send(403, {"error": "forbidden"})
            if app.password and path in ("/api/logout", "/api/quit"):
                return self._log_out()  # on a server, Shut Down just logs you off
            if path in ("/api/library/add", "/api/library/preview"):
                return self._run(self._library_upload, path)
            if path not in routes_post and path != "/api/terms":
                return self._send(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_UPLOAD * 2:
                    return self._send(413, {"error": "Too big."})
                body = json.loads(self.rfile.read(n) or b"{}")
            except (ValueError, json.JSONDecodeError):
                return self._send(400, {"error": "Bad request."})
            if path == "/api/terms":
                return self._run(app.accept_terms, self._who(), body)
            self._run(routes_post[path], body)

        def _library_upload(self, path):
            """The file itself is the body, not JSON: print files are too big to hold in memory."""
            query = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            try:
                n = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                n = 0
            self.close_connection = True  # whatever goes wrong, don't read the rest as a new request
            self.connection.settimeout(60)  # a phone that goes quiet mustn't hold this open for ever
            try:
                if path == "/api/library/preview":
                    if n > library.MAX_THUMB:
                        raise library.TooBig("That preview is too big.")
                    return app.library.add_preview(query.get("id"), self.rfile.read(n))
                return app.library.add(query.get("name"), n, self.rfile.read)
            except TimeoutError:
                raise Problem("The file stopped arriving. Check your connection and try again.")

        def _library_file(self, path):
            # /library/<id>/file or /preview, with ?download to save it. Reached by <img>, which
            # can't send the page's token: being logged on and the unguessable id protect it.
            parts = path.split("/")
            if len(parts) != 4 or parts[3] not in ("file", "preview"):
                return self._send(404, {"error": "not found"})
            try:
                full, item = app.library.open(parts[2], parts[3])
                f = open(full, "rb")
            except (library.LibraryProblem, OSError):
                return self._send(404, {"error": "not found"})
            with f:
                if parts[3] == "preview":
                    ctype, save = ("image/png" if f.read(1) == b"\x89" else "image/jpeg"), False
                    f.seek(0)
                else:
                    ctype = library.SHOWN.get(item["ext"])
                    save = ctype is None or "download" in urlparse(self.path).query
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream" if save else ctype)
                self.send_header("Content-Length", str(os.fstat(f.fileno()).st_size))
                self.send_header("Content-Disposition", ("attachment" if save else "inline") +
                                 "; filename*=UTF-8''" + quote(item["name"], safe=""))
                if not save:  # an uploaded SVG can hold scripts: never let one run, or load anything
                    self.send_header("Content-Security-Policy", "sandbox; default-src 'none'; "
                                     "style-src 'unsafe-inline'; img-src data:")
                self.send_header("X-Content-Type-Options", "nosniff")
                self.send_header("Cache-Control", "no-store")
                self.send_header("Cross-Origin-Resource-Policy", "same-origin")
                self.end_headers()
                try:
                    shutil.copyfileobj(f, self.wfile, 256 * 1024)
                except OSError:
                    pass  # they closed the page part way

        def _studio_picture(self, picture_id):
            """One that an AI made, waiting to be saved. Protected the same way as Library files."""
            try:
                full, picture = app.studio.open(picture_id)
                with open(full, "rb") as f:
                    data = f.read()
            except (library.LibraryProblem, OSError):
                return self._send(404, {"error": "not found"})
            self._send(200, data, library.SHOWN[picture["ext"]], headers=[("Cross-Origin-Resource-Policy", "same-origin")])

        def _uploaded_photo(self, name):
            """A photo that was added here. (The pretend shop's photos are these too.)"""
            ctype = PHOTO_TYPES.get(os.path.splitext(name)[1].lower())
            full = os.path.join(eb.HERE, "images", name)
            if not ctype or os.path.basename(name) != name or not os.path.isfile(full):
                return self._send(404, {"error": "not found"})
            with open(full, "rb") as f:
                self._send(200, f.read(), ctype)

        def _static(self, path):
            if path == "/":
                path = "/index.html"
            full = os.path.normpath(os.path.join(WEB_DIR, path.lstrip("/")))
            if not full.startswith(WEB_DIR + os.sep) or not os.path.isfile(full):
                return self._send(404, b"Not found", "text/plain")
            with open(full, "rb") as f:
                data = f.read()
            if full.endswith("index.html"):
                data = data.replace(b"__TOKEN__", app.token.encode())
            ctype = mimetypes.guess_type(full)[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/javascript",):
                ctype += "; charset=utf-8"
            self._send(200, data, ctype)

    return Handler


def free_port(preferred=8095):
    with socket.socket() as s:
        try:
            s.bind(("127.0.0.1", preferred))
            return preferred
        except OSError:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]


class Server(ThreadingHTTPServer):
    # A browser asks for the page's files all at once. The default queue holds 5
    # waiting connections, so the rest were refused and parts of BatchwiseLab
    # (whole apps) went missing at random.
    request_queue_size = 128


def serve(app, port=None, open_browser=True):
    port = port or free_port()
    holder = [port]
    server = Server(("127.0.0.1", port), make_handler(app, holder))
    holder[0] = server.server_address[1]
    app.server = server
    url = f"http://127.0.0.1:{holder[0]}/"
    return server, url


def set_password(path):
    """Ask for a new password (twice) and save it, salted and hashed, to path."""
    while True:
        first = getpass.getpass("New BatchwiseLab password (at least 10 characters): ")
        if len(first) < 10:
            print("That's too short. Use at least 10 characters.")
            continue
        if getpass.getpass("Type it again: ") != first:
            print("Those didn't match. Try again.")
            continue
        break
    save_password(path, first)
    print(f"Password saved to {path}.")


def save_password(path, password):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(hash_password(password), f)


def main(argv=None):
    ap = argparse.ArgumentParser(description="The desktop interface for the Etsy bulk tool.")
    ap.add_argument("--demo", action="store_true", help="use a pretend 447-listing shop")
    ap.add_argument("--port", type=int, help="port to use (default 8095)")
    ap.add_argument("--no-browser", action="store_true", help="don't open the browser")
    ap.add_argument("--demo-folder", help="with --demo: keep the pretend shop in this folder (default demo/)")
    ap.add_argument("--password-file", help="ask for the password saved in this file (see --set-password)")
    ap.add_argument("--set-password", action="store_true", help="with --password-file: choose the password, then stop")
    ap.add_argument("--public-host", help="the web address an https proxy in front reaches this by, "
                    "e.g. leopardos.example.com (needs --password-file)")
    args = ap.parse_args(argv)
    if args.set_password:
        if not args.password_file:
            ap.error("--set-password needs --password-file PATH")
        return set_password(args.password_file)
    password = None
    if args.password_file:
        try:
            with open(args.password_file, encoding="utf-8") as f:
                password = json.load(f)
        except (OSError, ValueError, KeyError):
            ap.error(f"Couldn't read the password file {args.password_file}. Make one with --set-password.")
    # who is logged on, kept next to the password so a restart or update doesn't log anyone off
    state_file = args.password_file and os.path.join(os.path.dirname(os.path.abspath(args.password_file)), "logins.json")
    if args.public_host and not password:
        ap.error("--public-host needs --password-file, so strangers can't use your shop.")
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass

    if args.demo:
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        from demo_shop import use_pretend_shop
        _, save = use_pretend_shop(*([os.path.abspath(args.demo_folder)] if args.demo_folder else []))
        app = App(demo=True, save_demo=save, password=password, public_host=args.public_host, state_file=state_file)
    else:
        if getattr(sys, "frozen", False):
            eb.set_workdir(eb.app_home())
        os.makedirs(eb.HERE, exist_ok=True)
        app = App(password=password, public_host=args.public_host, state_file=state_file)

    app.tidy()
    server, url = serve(app, args.port)
    if args.public_host:
        url = f"https://{args.public_host}/"
        args.no_browser = True
    print(f"BatchwiseLab is running at {url}", flush=True)
    print("Keep this window open while you use it. Close it (or press Ctrl+C) to stop.")
    if not args.no_browser:
        threading.Timer(0.5, lambda: OPEN_BROWSER(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    print("\nBatchwiseLab has shut down. Goodbye!")


if __name__ == "__main__":
    main()
