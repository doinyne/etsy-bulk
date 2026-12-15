#!/usr/bin/env python3
"""
The desktop interface for the Etsy bulk tool: a 1990s-style desktop in your browser.

    python etsy_web.py            # your real shop (same files as etsy_bulk.py)
    python etsy_web.py --demo     # a pretend 447-listing shop to play with

It runs a small web server on this computer only (127.0.0.1) and opens your
browser. Edits you make are written to the same listings.csv / variations.csv
the command line uses, and sending goes through the same checks and safety
rules (dry run first, never overwrite newer changes, everything logged).
"""
import argparse
import base64
import contextlib
import json
import mimetypes
import os
import re
import secrets
import socket
import sys
import threading
import time
import webbrowser
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import unquote, urlparse

import etsy_bulk as eb

OPEN_BROWSER = webbrowser.open  # kept before demo mode swaps in the pretend Etsy sign-in
ROOT = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
WEB_DIR = os.path.join(ROOT, "web")
LISTING_FIELDS = set(eb.EDITABLE)
VARIATION_FIELDS = {"price", "quantity", "sku", "is_enabled"}
MAX_UPLOAD = 25 * 1024 * 1024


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
    def __init__(self, demo=False, save_demo=None):
        self.demo, self.save_demo = demo, save_demo
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.RLock()
        self.job = None
        self.server = None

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

    def state(self):
        snap = self.snapshot()
        configured = os.path.exists(eb.CONFIG_FILE)
        pending = problems = 0
        if snap and os.path.exists(eb.LISTINGS_CSV):
            with self.lock:
                lc, ic, probs = eb.plan_changes(snap)
            pending = len(set(lc) | set(ic))
            problems = len(probs)
        return {
            "demo": self.demo, "configured": configured,
            "signed_in": os.path.exists(eb.TOKEN_FILE),
            "shop_name": snap.get("shop_name") or ("TheLeopardsPrints" if self.demo else None),
            "exported_at": snap.get("exported_at"),
            "listing_count": len(snap.get("listings", {})),
            "pending_listings": pending, "problems": problems,
            "folder": eb.HERE,
            "job": self.job.summary() if self.job else None,
        }

    def listings(self):
        snap = self.snapshot()
        if not snap or not os.path.exists(eb.LISTINGS_CSV):
            return {"listings": [], "sections": [], "exported_at": None}
        secmap = {int(k): v for k, v in snap["sections"].items()}
        with self.lock:
            rows = eb.read_csv(eb.LISTINGS_CSV)
            vrows = eb.read_csv(eb.VARIATIONS_CSV) if os.path.exists(eb.VARIATIONS_CSV) else []
            lc, ic, problems = eb.plan_changes(snap)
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
                "changed": lid in lc or lid in ic, "problems": probs.get(lid, []),
            })
        return {"listings": out, "sections": sorted(secmap.values()),
                "exported_at": snap.get("exported_at")}

    def review(self):
        snap = self.snapshot()
        if not snap:
            return {"listings": [], "problems": [], "counts": {"listings": 0, "changes": 0, "problems": 0}}
        secmap = {int(k): v for k, v in snap["sections"].items()}
        with self.lock:
            lc, ic, problems = eb.plan_changes(snap)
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
        plist = []
        for p in problems:
            m = re.match(r"(\d+)", p)
            lid = m.group(1) if m else ""
            plist.append({"listing_id": lid,
                          "title": snap["listings"].get(lid, {}).get("title", ""),
                          "message": p[len(lid):].lstrip(" :") if lid else p})
        changes = sum(len(g["changes"]) for g in groups.values())
        return {"listings": list(groups.values()), "problems": plist,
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
        return {"ok": True}

    def discard(self, body):
        """Put edits back to what Etsy has (per the last download). Narrow it with
        listing_id, and with field (a listing field or price/quantity/sku/is_enabled)
        and/or variation (e.g. "Size: A3")."""
        self.busy()
        lid, field, variation = body.get("listing_id"), body.get("field"), body.get("variation")
        lid = str(lid) if lid else None
        if field and field not in LISTING_FIELDS | VARIATION_FIELDS:
            raise Problem(f"'{field}' can't be discarded here.")
        snap = self.snapshot()
        if not snap:
            raise Problem("Download your shop first.")
        secmap = {int(k): v for k, v in snap["sections"].items()}
        do_listing = variation is None and (not field or field in LISTING_FIELDS)
        do_variations = not field or field in VARIATION_FIELDS
        with self.lock:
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
        return {"ok": True}

    def upload(self, body):
        name = os.path.basename(body.get("name") or "")
        stem, ext = os.path.splitext(re.sub(r"[^\w.\- ]", "", name).strip() or "photo.jpg")
        if ext.lower() not in (".jpg", ".jpeg", ".png", ".gif", ".webp"):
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
        st = self.state()
        if st["pending_listings"] and not body.get("discard"):
            raise Problem(f"You have unsent changes on {st['pending_listings']} listing(s). "
                          f"Downloading again would throw them away.")
        return self.start("Download my shop", lambda: eb.cmd_export(argparse.Namespace()))

    def send(self, body):
        return self.start("Send changes to Etsy",
                          lambda: eb.cmd_apply(argparse.Namespace(go=True, previewed=True)))

    def sign_in(self, body):
        if not os.path.exists(eb.CONFIG_FILE):
            raise Problem("Add your Etsy app keys first.")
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
def make_handler(app, port_holder):
    routes_get = {
        "/api/state": lambda q: app.state(),
        "/api/listings": lambda q: app.listings(),
        "/api/review": lambda q: app.review(),
        "/api/history": lambda q: app.history(),
        "/api/job": lambda q: {"job": app.job.summary() if app.job else None},
    }
    routes_post = {
        "/api/edits": app.edit, "/api/discard": app.discard, "/api/keys": app.save_keys,
        "/api/upload": app.upload, "/api/refresh": app.refresh, "/api/send": app.send,
        "/api/signin": app.sign_in, "/api/check-new": app.check_new, "/api/create": app.create,
        "/api/delete": app.delete, "/api/open-folder": app.open_folder, "/api/quit": app.quit,
    }

    class Handler(BaseHTTPRequestHandler):
        server_version = "LeopardOS/97"

        def log_message(self, *a):
            pass

        def _send(self, status, body, ctype="application/json; charset=utf-8"):
            data = body if isinstance(body, bytes) else json.dumps(body).encode()
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _host_ok(self):
            # Only answer requests addressed to this computer (blocks DNS rebinding).
            host = (self.headers.get("Host") or "").lower()
            return host in (f"127.0.0.1:{port_holder[0]}", f"localhost:{port_holder[0]}")

        def _api_ok(self):
            return secrets.compare_digest(self.headers.get("X-Token") or "", app.token)

        def _run(self, fn, *args):
            try:
                self._send(200, fn(*args))
            except Busy as e:
                self._send(409, {"error": str(e)})
            except Problem as e:
                self._send(400, {"error": str(e)})
            except SystemExit as e:
                self._send(400, {"error": str(e.code).strip()})
            except Exception as e:  # keep the desktop alive, but say what happened
                self._send(500, {"error": f"Something unexpected went wrong: {e!r}"})

        def do_GET(self):
            if not self._host_ok():
                return self._send(403, {"error": "forbidden"})
            path = unquote(urlparse(self.path).path)
            if path.startswith("/api/"):
                if not self._api_ok():
                    return self._send(403, {"error": "forbidden"})
                if path.startswith("/api/log/"):
                    return self._run(app.log, path[len("/api/log/"):])
                if path in routes_get:
                    return self._run(routes_get[path], None)
                return self._send(404, {"error": "not found"})
            self._static(path)

        def do_POST(self):
            if not self._host_ok() or not self._api_ok():
                return self._send(403, {"error": "forbidden"})
            path = urlparse(self.path).path
            if path not in routes_post:
                return self._send(404, {"error": "not found"})
            try:
                n = int(self.headers.get("Content-Length") or 0)
                if n > MAX_UPLOAD * 2:
                    return self._send(413, {"error": "Too big."})
                body = json.loads(self.rfile.read(n) or b"{}")
            except (ValueError, json.JSONDecodeError):
                return self._send(400, {"error": "Bad request."})
            self._run(routes_post[path], body)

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
    # waiting connections, so the rest were refused and parts of LeopardOS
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


def main(argv=None):
    ap = argparse.ArgumentParser(description="The desktop interface for the Etsy bulk tool.")
    ap.add_argument("--demo", action="store_true", help="use a pretend 447-listing shop")
    ap.add_argument("--port", type=int, help="port to use (default 8095)")
    ap.add_argument("--no-browser", action="store_true", help="don't open the browser")
    ap.add_argument("--demo-folder", help="with --demo: keep the pretend shop in this folder (default demo/)")
    args = ap.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="replace")
        except (AttributeError, ValueError):
            pass

    if args.demo:
        sys.path.insert(0, os.path.join(ROOT, "tests"))
        from demo_shop import use_pretend_shop
        _, save = use_pretend_shop(*([os.path.abspath(args.demo_folder)] if args.demo_folder else []))
        app = App(demo=True, save_demo=save)
    else:
        if getattr(sys, "frozen", False):
            eb.set_workdir(eb.app_home())
        os.makedirs(eb.HERE, exist_ok=True)
        app = App()

    server, url = serve(app, args.port)
    print(f"LeopardOS is running at {url}")
    print("Keep this window open while you use it. Close it (or press Ctrl+C) to stop.")
    if not args.no_browser:
        threading.Timer(0.5, lambda: OPEN_BROWSER(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    print("\nLeopardOS has shut down. Goodbye!")


if __name__ == "__main__":
    main()
