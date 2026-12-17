"""
Design Studio: make artwork with whichever AI company the user has an account with.

The user pastes in their own key, so that company charges them directly. Keys are kept
in ai.json in the shop's folder (readable only by this computer's user) and never sent
back to the page. Finished pictures wait in studio/ until they're saved to the Library
or thrown away, so one that has been paid for isn't lost by closing the window.

Each request is sent once and never retried: trying again could charge the user twice.
"""
import base64
import json
import os
import re
import secrets
import shutil
import struct
import threading
import time
import zlib
from urllib.parse import urlparse

import requests

import etsy_bulk as eb
import etsy_library as library

MAX_PROMPT = 4000
MAX_AT_ONCE = 4                  # pictures being made at the same time
MAX_WAITING = 60                 # pictures not yet saved or thrown away
MAX_REPLY = 300 * library.MB     # the biggest pictures arrive as very long text
TIMEOUT = (15, 600)              # big pictures can take minutes

SHAPES = ["1:1", "2:3", "3:4", "4:5", "3:2", "4:3", "5:4"]
SIZES = ["1K", "2K", "4K", "8K"]
BASIC_SIZES = {"1:1": "1024x1024", "2:3": "1024x1536", "3:2": "1536x1024"}
# the most pixels to ask OpenAI for. 4K is the most it allows.
PIXELS = {"1K": 1_600_000, "2K": 3_686_400, "4K": 8_294_400}

PROVIDERS = {
    "openrouter": {"name": "OpenRouter", "about": "One account for dozens of AIs, including ones from Google, OpenAI and Black Forest Labs.",
                   "keys": "https://openrouter.ai/settings/keys"},
    "openai": {"name": "OpenAI", "about": "The company behind ChatGPT.", "keys": "https://platform.openai.com/api-keys"},
    "gemini": {"name": "Google Gemini", "about": "Google's AI, whose picture makers are called Nano Banana.",
               "keys": "https://aistudio.google.com/apikey"},
    "custom": {"name": "Another AI", "about": "Any AI that works the same way as OpenAI's, including one on your own computer.", "keys": None},
}
PRACTICE = {"id": "practice", "name": "Practice AI", "practice": True,
            "models": [{"id": "practice", "name": "Pretend pictures (free)", "shapes": SHAPES, "sizes": ["1K"]}]}


class AIProblem(library.LibraryProblem):
    """Something the user can put right; the message is shown to them."""


# ----------------------------------------------------------------------------
# Talking to the AI companies
# ----------------------------------------------------------------------------
def _ask(name, method, url, key="", headers=None, body=None):
    """One request. Gives the reply's JSON, or raises AIProblem in plain English."""
    try:
        with requests.request(method, url, headers=headers or {}, json=body, timeout=TIMEOUT if body else (15, 30),
                              stream=True, allow_redirects=False) as r:
            data = _read(r)
            status = r.status_code
    except requests.Timeout:
        raise AIProblem(f"{name} took too long to answer. Check your account there before trying again, in case it charged you.")
    except requests.RequestException:
        raise AIProblem(f"Couldn't reach {name}, or the connection dropped. Check your internet connection and try again.")
    try:
        reply = json.loads(data)
    except ValueError:
        reply = None
    if status == 200 and isinstance(reply, (dict, list)):
        return reply
    raise _problem(name, status, reply, key)


def _read(r):
    parts, size = [], 0
    for chunk in r.iter_content(256 * 1024):
        size += len(chunk)
        if size > MAX_REPLY:
            raise AIProblem("That picture is too big to bring back. Choose a smaller size.")
        parts.append(chunk)
    return b"".join(parts)


def _problem(name, status, reply, key):
    if isinstance(reply, list) and reply:  # Google wraps some errors in a list
        reply = reply[0]
    error = reply.get("error") if isinstance(reply, dict) else None
    error = error if isinstance(error, dict) else {"message": error if isinstance(error, str) else ""}
    said = " ".join(str(error.get("message") or "").split())
    if key:
        said = said.replace(key, "(your key)")
    code = str(error.get("code") or "")
    if status == 401 or code == "invalid_api_key" or "API_KEY_INVALID" in json.dumps(error):
        problem = AIProblem(f"{name} didn't accept your key. Check it in AI Accounts, or make a new one on their website.")
        problem.status = 401
        return problem
    if code == "moderation_blocked":
        text = f"{name} won't make that picture, because of its content rules. Try describing it differently."
    elif status == 402 or code in ("insufficient_quota", "billing_hard_limit_reached"):
        text = f"Your {name} account has run out of credit. Add some on their website, then try again."
    elif status == 429:
        text = f"{name} says you've reached a limit. Wait a minute and try again, or check your credit and limits on their website."
    elif status >= 500:
        text = f"{name} is having trouble at the moment. Try again in a few minutes."
    elif status == 404:
        text = f"{name} couldn't find that. The AI you chose may have been withdrawn: press Check again in AI Accounts."
    else:
        text = f"{name} turned that down (error {status})."
    if said and code != "moderation_blocked":
        text += f' It said: "{said[:300]}"'
    problem = AIProblem(text)
    problem.status = status
    return problem


def _picture(text):
    """The bytes of a picture that arrived as base64, and what kind it is."""
    try:
        return _checked(base64.b64decode(text or "", validate=True))
    except ValueError:
        raise AIProblem("The picture didn't arrive properly.")


def _checked(data):
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return data, "png"
    if data[:3] == b"\xff\xd8\xff":
        return data, "jpg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return data, "webp"
    raise AIProblem("What came back wasn't a picture this app can use. Try a different AI.")


def _bearer(key):
    return {"Authorization": f"Bearer {key}"} if key else {}


def pixels(shape, size):
    """Width x height for OpenAI: the exact shape, with both sides a multiple of 16."""
    if size == "1K" and shape in BASIC_SIZES:
        return BASIC_SIZES[shape]
    w, h = (int(n) for n in shape.split(":"))
    k = 1
    while (w * 16 * (k + 1)) * (h * 16 * (k + 1)) <= PIXELS[size] and max(w, h) * 16 * (k + 1) <= 3840:
        k += 1
    return f"{w * 16 * k}x{h * 16 * k}"


class OpenAI:
    name = "OpenAI"
    base = "https://api.openai.com/v1"

    def __init__(self, saved):
        self.key = saved.get("key") or ""

    def models(self):
        reply = _ask(self.name, "GET", f"{self.base}/models", self.key, _bearer(self.key))
        ids = [str(m.get("id")) for m in reply.get("data") or []]
        ids = [i for i in ids if i.startswith("gpt-image-") and not re.search(r"-\d{4}-\d\d-\d\d$", i)]
        return [self._model(i) for i in sorted(ids, reverse=True)]

    @staticmethod
    def _model(model_id):
        version = re.match(r"gpt-image-(\d+)", model_id)
        any_size = version and int(version[1]) >= 2  # older ones make three sizes only
        return {"id": model_id, "name": model_id.replace("gpt-image", "GPT Image").replace("-", " "),
                "shapes": SHAPES if any_size else list(BASIC_SIZES), "sizes": list(PIXELS) if any_size else ["1K"]}

    def make(self, model, prompt, shape, size):
        reply = _ask(self.name, "POST", f"{self.base}/images/generations", self.key, _bearer(self.key),
                     {"model": model["id"], "prompt": prompt, "n": 1, "size": pixels(shape, size)})
        return self._first(reply), None

    def _first(self, reply):
        first = (reply.get("data") or [{}])[0]
        if not first.get("b64_json"):
            raise AIProblem(f"{self.name} answered, but didn't send a picture. Try describing it differently.")
        return _picture(first["b64_json"])


class Custom(OpenAI):
    """Any service with OpenAI's way of asking: POST {address}/images/generations."""
    name = "Your AI"

    def __init__(self, saved):
        super().__init__(saved)
        self.base = saved.get("url") or ""
        self.model = saved.get("model") or ""

    def models(self):
        try:
            _ask(self.name, "GET", f"{self.base}/models", self.key, _bearer(self.key))
        except AIProblem as e:  # plenty of them have no list of models: only a refused key or no answer matters
            if getattr(e, "status", None) in (None, 401, 403):
                raise
        return [{"id": self.model, "name": self.model, "shapes": list(BASIC_SIZES), "sizes": ["1K"]}]

    def _first(self, reply):
        first = (reply.get("data") or [{}])[0]
        link = first.get("url")
        if first.get("b64_json") or not link:
            return super()._first(reply)
        if str(link).startswith("data:"):
            return _picture(str(link).partition(",")[2])
        to, base = urlparse(str(link)), urlparse(self.base)
        if to.scheme != "https" and (to.scheme, to.netloc) != (base.scheme, base.netloc):
            raise AIProblem("The picture's address isn't secure, so it wasn't fetched.")
        try:
            with requests.get(link, timeout=(15, 120), stream=True, allow_redirects=False) as r:
                if r.status_code != 200:
                    raise AIProblem("The picture was made, but couldn't be fetched.")
                return _checked(_read(r))
        except requests.RequestException:
            raise AIProblem("The picture was made, but couldn't be fetched.")


class Gemini:
    name = "Google Gemini"
    base = "https://generativelanguage.googleapis.com/v1beta"

    def __init__(self, saved):
        self.key = saved.get("key") or ""

    def _headers(self):
        return {"x-goog-api-key": self.key, "Api-Revision": "2026-05-20"}

    def models(self):
        reply = _ask(self.name, "GET", f"{self.base}/models?pageSize=1000", self.key, self._headers())
        found = []
        for m in reply.get("models") or []:
            model_id = str(m.get("name") or "").rpartition("/")[2]
            if model_id.startswith("gemini") and re.search(r"-image$|nano-banana", model_id):
                found.append({"id": model_id, "name": m.get("displayName") or model_id, "shapes": SHAPES, "sizes": self._sizes(model_id)})
        return sorted(found, key=lambda m: ("nano-banana" in m["id"], m["id"]), reverse=True)

    @staticmethod
    def _sizes(model_id):
        if "lite" in model_id or "2.5" in model_id:
            return ["1K"]
        return SIZES if "nano-banana-3" in model_id else SIZES[:3]

    def make(self, model, prompt, shape, size):
        reply = _ask(self.name, "POST", f"{self.base}/interactions", self.key, self._headers(),
                     {"model": model["id"], "input": [{"type": "text", "text": prompt}],
                      "response_format": {"type": "image", "mime_type": "image/jpeg", "aspect_ratio": shape, "image_size": size}})
        said = ""
        for step in reply.get("steps") or []:
            if step.get("type") != "model_output":
                continue  # its "thoughts" can hold rough pictures
            for block in step.get("content") or []:
                if block.get("type") == "image" and block.get("data"):
                    return _picture(block["data"]), None
                said += str(block.get("text") or "")
        raise AIProblem(f"{self.name} didn't make a picture. Try describing it differently." +
                        (f' It said: "{" ".join(said.split())[:300]}"' if said.strip() else ""))


class OpenRouter(OpenAI):
    name = "OpenRouter"
    base = "https://openrouter.ai/api/v1"

    def models(self):
        _ask(self.name, "GET", f"{self.base}/key", self.key, _bearer(self.key))  # the list itself is open to anyone
        reply = _ask(self.name, "GET", f"{self.base}/images/models", self.key, _bearer(self.key))
        found = []
        for m in reply.get("data") or []:
            can = m.get("supported_parameters") or {}
            choices = lambda field: (can.get(field) or {}).get("values") or []
            shapes = [s for s in SHAPES if s in choices("aspect_ratio")]
            if not shapes or choices("output_format") == ["svg"] or re.search(r"\bedit\b", str(m.get("id"))):
                continue  # ones that only change a picture, or draw in a format shops can't print from
            found.append({"id": m["id"], "name": m.get("name") or m["id"], "shapes": shapes,
                          "sizes": [s for s in SIZES if s in choices("resolution")] or ["1K"],
                          "sized": bool(choices("resolution"))})
        return sorted(found, key=lambda m: m["name"].lower())

    def make(self, model, prompt, shape, size):
        body = {"model": model["id"], "prompt": prompt, "aspect_ratio": shape}
        if model.get("sized"):
            body["resolution"] = size
        reply = _ask(self.name, "POST", f"{self.base}/images", self.key, _bearer(self.key), body)
        cost = (reply.get("usage") or {}).get("cost")
        return self._first(reply), cost if isinstance(cost, (int, float)) else None


class Practice:
    """Draws a sunset itself, so the Studio can be tried without an account."""
    def __init__(self, saved=None):
        pass

    def make(self, model, prompt, shape, size):
        time.sleep(0.5)
        w, h = (int(n) for n in (BASIC_SIZES.get(shape) or pixels(shape, "1K")).split("x"))
        mix = lambda a, b, t: bytes(int(x + (y - x) * t) for x, y in zip(a, b))
        pick = lambda: [secrets.randbelow(200) + 40 for _ in range(3)]
        top, low, sun, sea = pick(), pick(), [255, 236, 190], pick()
        horizon, r, cx = int(h * 0.62), int(min(w, h) * 0.2), w // 2
        rows = []
        for y in range(h):
            sky = mix(top, low, y / horizon) if y < horizon else mix(sea, [10, 10, 30], (y - horizon) / (h - horizon))
            half = int(max(0, r * r - (y - horizon + r // 3) ** 2) ** 0.5)
            if y >= horizon:
                half = r // 2 if (y - horizon) // 14 % 2 and y - horizon < r else 0
            rows.append(b"\0" + sky * (cx - half) + bytes(sun) * (2 * half) + sky * (w - cx - half))
        part = lambda kind, data: struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        png = (b"\x89PNG\r\n\x1a\n" + part(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)) +
               part(b"IDAT", zlib.compress(b"".join(rows), 6)) + part(b"IEND", b""))
        return (png, "png"), 0


MAKERS = {"openai": OpenAI, "gemini": Gemini, "openrouter": OpenRouter, "custom": Custom, "practice": Practice}


# ----------------------------------------------------------------------------
# The Studio
# ----------------------------------------------------------------------------
class Studio:
    def __init__(self, lib, hosted=False, demo=False):
        self.library, self.hosted, self.demo = lib, hosted, demo
        self.lock = threading.RLock()
        self.runs = []  # being made, or failed: in memory only

    # -- files -----------------------------------------------------------------
    @property
    def folder(self):
        return os.path.join(eb.HERE, "studio")

    @property
    def settings_file(self):
        return os.path.join(eb.HERE, "ai.json")

    @staticmethod
    def _read_json(path, empty):
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, type(empty)) else empty
        except FileNotFoundError:
            return empty
        except (OSError, ValueError):
            raise AIProblem(f"{os.path.basename(path)} can't be read. Rename it, then try again.")

    @staticmethod
    def _write_json(path, data):
        fd = os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(path + ".tmp", path)

    def _accounts(self):
        # A shared website is no place for someone's key: everyone with the password could spend their money.
        return {} if self.hosted else self._read_json(self.settings_file, {})

    def _pictures(self):
        return self._read_json(os.path.join(self.folder, "pictures.json"), [])

    def _save_pictures(self, pictures):
        os.makedirs(self.folder, exist_ok=True)
        self._write_json(os.path.join(self.folder, "pictures.json"), pictures)

    def _path(self, picture):
        return os.path.join(self.folder, f"{picture['id']}.{picture['ext']}")

    # -- looking ---------------------------------------------------------------
    def status(self, _=None):
        with self.lock:
            saved = self._accounts()
            providers = [{"id": i, **p, "connected": i in saved, "models": saved.get(i, {}).get("models", []),
                          **({"url": saved[i].get("url"), "model": saved[i].get("model")} if i == "custom" and i in saved else {})}
                         for i, p in PROVIDERS.items()]
            if self.demo:
                providers.append({**PRACTICE, "connected": True})
            return {"providers": providers, "can_connect": not self.hosted, "runs": [dict(r) for r in self.runs],
                    "pictures": sorted(self._pictures(), key=lambda p: p["made"], reverse=True)}

    def open(self, picture_id):
        with self.lock:
            picture = next((p for p in self._pictures() if p["id"] == picture_id), None)
        if not picture or not os.path.isfile(self._path(picture)):
            raise AIProblem("That picture isn't here any more.")
        return self._path(picture), picture

    # -- accounts --------------------------------------------------------------
    def connect(self, body):
        """Check a key with the AI company (which costs nothing), then keep it."""
        if self.hosted:
            raise AIProblem("AI accounts can't be connected on this website yet, because everyone here shares one password.")
        provider = body.get("provider")
        if provider not in PROVIDERS:
            raise AIProblem("Choose an AI first.")
        with self.lock:
            old = self._accounts().get(provider, {})
        key = str(body.get("key") or "").strip() or ("" if body.get("url") else old.get("key", ""))
        if key and not re.fullmatch(r"[\x21-\x7e]{1,500}", key):
            raise AIProblem("That doesn't look like a key. Copy it again, without any spaces.")
        saved = {"key": key}
        if provider == "custom":
            saved["url"] = self._address(body.get("url") or old.get("url"), key)
            saved["model"] = str(body.get("model") or old.get("model") or "").strip()[:200]
            if not saved["model"]:
                raise AIProblem("Type the name of the model to use.")
        elif not key:
            raise AIProblem("Paste in your key first.")
        saved["models"] = MAKERS[provider](saved).models()
        if not saved["models"]:
            raise AIProblem(f"That key works, but {PROVIDERS[provider]['name']} isn't offering it any AIs that make pictures.")
        with self.lock:
            self._write_json(self.settings_file, {**self._accounts(), provider: saved})
        return self.status()

    @staticmethod
    def _address(url, key):
        url = str(url or "").strip().rstrip("/")
        url = re.sub(r"/images/generations$", "", url)
        to = urlparse(url)
        if to.scheme not in ("http", "https") or not to.hostname or to.username or to.query or to.fragment:
            raise AIProblem("Type the AI's full web address, e.g. https://api.example.com/v1")
        if to.scheme == "http" and key and to.hostname not in ("localhost", "127.0.0.1", "::1"):
            raise AIProblem("That address starts with http, so your key could be read on the way. Use one that starts with https.")
        return url

    def disconnect(self, body):
        with self.lock:
            saved = self._accounts()
            if saved.pop(body.get("provider"), None):
                self._write_json(self.settings_file, saved)
        return self.status()

    # -- making ----------------------------------------------------------------
    def make(self, body):
        prompt = str(body.get("prompt") or "").strip()
        if not prompt:
            raise AIProblem("Describe the picture you want first.")
        if len(prompt) > MAX_PROMPT:
            raise AIProblem(f"That description is too long. Keep it under {MAX_PROMPT} characters.")
        count = body.get("count", 1)
        if type(count) is not int or not 1 <= count <= MAX_AT_ONCE:
            raise AIProblem(f"You can make 1 to {MAX_AT_ONCE} pictures at a time.")
        with self.lock:
            provider = next((p for p in self.status()["providers"] if p["id"] == body.get("provider") and p["connected"]), None)
            if not provider:
                raise AIProblem("Connect that AI first, in AI Accounts.")
            model = next((m for m in provider["models"] if m["id"] == body.get("model")), None)
            if not model:
                raise AIProblem("Choose which AI to use.")
            shape, size = body.get("shape"), body.get("size")
            if shape not in model["shapes"] or size not in model["sizes"]:
                raise AIProblem(f"{model['name']} can't make that shape or size.")
            making = sum(r["status"] == "making" for r in self.runs)
            if making + count > MAX_AT_ONCE:
                raise AIProblem(f"Up to {MAX_AT_ONCE} pictures can be made at once. Wait for some to finish.")
            if len(self._pictures()) + making + count > MAX_WAITING:
                raise AIProblem("There are a lot of pictures waiting here. Save the ones you want to the Library and throw the rest away first.")
            os.makedirs(self.folder, exist_ok=True)
            if shutil.disk_usage(self.folder).free < library.KEEP_FREE:
                raise AIProblem("There isn't enough free disk space to make pictures.")
            maker = MAKERS[provider["id"]](self._accounts().get(provider["id"], {}))
            runs = [{"id": secrets.token_hex(16), "status": "making", "prompt": prompt, "provider": provider["id"],
                     "made_with": f"{provider['name']}: {model['name']}", "model": model["id"], "shape": shape, "size": size,
                     "started": time.time()} for _ in range(count)]
            self.runs += runs
        for run in runs:
            threading.Thread(target=self._make_one, args=(maker, model, run), daemon=True).start()
        return self.status()

    def _make_one(self, maker, model, run):
        try:
            (data, ext), cost = maker.make(model, run["prompt"], run["shape"], run["size"])
            picture = {k: run[k] for k in ("id", "prompt", "provider", "made_with", "model", "shape", "size")}
            picture.update(ext=ext, bytes=len(data), made=time.time(), cost=cost)
            with open(self._path(picture), "wb") as f:
                f.write(data)
            size = library.picture_size(self._path(picture))
            if size:
                picture["width"], picture["height"] = size
            with self.lock:
                self._save_pictures(self._pictures() + [picture])
                self.runs.remove(run)
        except AIProblem as e:
            run.update(status="failed", error=str(e))
        except Exception as e:  # never leave it saying "making" for ever
            run.update(status="failed", error=f"Something unexpected went wrong ({type(e).__name__}).")

    # -- keeping ---------------------------------------------------------------
    def keep(self, body):
        """Move a picture to the Library."""
        with self.lock:
            path, picture = self.open(body.get("id"))
            stem = library.clean_name(str(body.get("name") or "").strip() + ".x")[0]
            stem = stem or library.clean_name(" ".join(picture["prompt"].split())[:50] + ".x")[0] or "Artwork"
            with open(path, "rb") as f:
                item = self.library.add(f"{stem}.{picture['ext']}", os.path.getsize(path), f.read,
                                        made={"made_with": picture["made_with"], "prompt": picture["prompt"]})["item"]
            self._remove({picture["id"]})
        return {"item": item}

    def discard(self, body):
        ids = {str(i) for i in body.get("ids") or []}
        with self.lock:
            self._remove(ids)
            self.runs = [r for r in self.runs if r["id"] not in ids or r["status"] == "making"]
        return self.status()

    def _remove(self, ids):
        pictures = self._pictures()
        self._save_pictures([p for p in pictures if p["id"] not in ids])
        for p in pictures:
            if p["id"] in ids and os.path.exists(self._path(p)):
                os.remove(self._path(p))
