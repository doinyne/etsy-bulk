"""
Library: the artwork, designs, text and fonts a shop keeps for printing.

Files are stored exactly as they were added, in library/files under the shop's
folder, under random ids (so a file's address can't be guessed). library/library.json
lists them. Small preview pictures are made by the browser, not here: opening a
huge print file could use more memory than the server has.
"""
import json
import os
import re
import secrets
import shutil
import struct
import threading
import time

import etsy_bulk as eb

MB, GB = 1024 * 1024, 1024 ** 3
MAX_FILE = 200 * MB          # one file
MAX_THUMB = 600 * 1024       # one preview picture
MAX_TEXT = 1 * MB            # text that can be written and edited here
KEEP_FREE = 1 * GB           # never fill the disk: the rest of the tool needs it
HOSTED_LIMIT = 5 * GB        # everything together, on a server (no limit on your own computer)

KINDS = {
    "picture": ("png", "jpg", "jpeg", "webp", "gif", "bmp", "tif", "tiff", "heic", "heif", "avif", "svg"),
    "design": ("pdf", "psd", "psb", "ai", "eps", "afdesign", "afphoto", "procreate", "cdr", "dxf", "xcf"),
    "text": ("txt", "md", "rtf", "doc", "docx", "odt"),
    "font": ("ttf", "otf", "woff", "woff2"),
}
KIND_OF = {ext: kind for kind, exts in KINDS.items() for ext in exts}
EDITABLE = ("txt", "md")
# The only types a browser is allowed to show. Everything else is download-only.
SHOWN = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif",
         "bmp": "image/bmp", "avif": "image/avif", "tif": "image/tiff", "tiff": "image/tiff",
         "heic": "image/heic", "heif": "image/heif", "svg": "image/svg+xml",
         "txt": "text/plain; charset=utf-8", "md": "text/plain; charset=utf-8"}


class LibraryProblem(Exception):
    """Something the user can put right; the message is shown to them."""


class TooBig(LibraryProblem):
    pass


def clean_name(name):
    """A safe name to show and download by: no folders, no control characters."""
    name = re.split(r"[\\/]", str(name or ""))[-1]
    name = "".join(c for c in name if c.isprintable() and c not in '<>:"|?*').strip()
    stem, dot, ext = name.rpartition(".")
    return (stem if dot else name).strip(". ")[:120].strip(), ext.lower() if dot else ""


def picture_size(path):
    """(width, height) in pixels, read from the start of the file, or None."""
    try:
        with open(path, "rb") as f:
            head = f.read(32)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                size = struct.unpack(">II", head[16:24])
            elif head[:6] in (b"GIF87a", b"GIF89a"):
                size = struct.unpack("<HH", head[6:10])
            elif head[:2] == b"BM":
                w, h = struct.unpack("<ii", head[18:26])
                size = w, abs(h)
            elif head[:4] == b"8BPS":
                h, w = struct.unpack(">II", head[14:22])
                size = w, h
            elif head[:4] == b"RIFF" and head[8:12] == b"WEBP":
                size = _webp_size(head)
            elif head[:2] == b"\xff\xd8":
                size = _jpeg_size(f)
            elif head[:4] in (b"II*\0", b"MM\0*"):
                size = _tiff_size(f, head)
            else:
                return None
        return size if size and all(0 < n < 1_000_000 for n in size) else None
    except (OSError, struct.error, IndexError):
        return None


def _webp_size(head):
    if head[12:16] == b"VP8X":
        return (1 + int.from_bytes(head[24:27], "little"), 1 + int.from_bytes(head[27:30], "little"))
    if head[12:16] == b"VP8L":
        bits = int.from_bytes(head[21:25], "little")
        return (bits & 0x3FFF) + 1, (bits >> 14 & 0x3FFF) + 1
    if head[12:16] == b"VP8 ":
        w, h = struct.unpack("<HH", head[26:30])
        return w & 0x3FFF, h & 0x3FFF
    return None


def _jpeg_size(f):
    f.seek(2)
    for _ in range(1000):
        byte = f.read(1)
        while byte and byte != b"\xff":
            byte = f.read(1)
        while byte == b"\xff":
            byte = f.read(1)
        if not byte or byte in (b"\xd9", b"\xda"):
            return None
        marker = byte[0]
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            continue
        length = struct.unpack(">H", f.read(2))[0]
        if 0xC0 <= marker <= 0xCF and marker not in (0xC4, 0xC8, 0xCC):
            h, w = struct.unpack(">xHH", f.read(5))
            return w, h
        f.seek(length - 2, 1)
    return None


def _tiff_size(f, head):
    end = "<" if head[:2] == b"II" else ">"
    f.seek(struct.unpack(end + "I", head[4:8])[0])
    found = {}
    for _ in range(struct.unpack(end + "H", f.read(2))[0]):
        entry = f.read(12)
        tag, kind = struct.unpack(end + "HH", entry[:4])
        if tag in (256, 257):
            found[tag] = struct.unpack(end + ("H" if kind == 3 else "I"), entry[8:10 if kind == 3 else 12])[0]
    return (found[256], found[257]) if len(found) == 2 else None


class Library:
    def __init__(self, hosted=False):
        self.hosted = hosted
        self.lock = threading.RLock()

    # -- where things are ------------------------------------------------------
    @property
    def folder(self):
        return os.path.join(eb.HERE, "library")

    def _path(self, item):
        return os.path.join(self.folder, "files", f"{item['id']}.{item['ext']}")

    def _thumb(self, item):
        return os.path.join(self.folder, "previews", item["id"])

    def _load(self):
        try:
            with open(os.path.join(self.folder, "library.json"), encoding="utf-8") as f:
                return json.load(f)["items"]
        except FileNotFoundError:
            return []
        except (OSError, ValueError, KeyError, TypeError):
            # never start again with an empty list: that would lose track of the files
            raise LibraryProblem("The Library's list of files (library/library.json) can't be read. "
                                 "Your files are still in library/files.")

    def _save(self, items):
        os.makedirs(self.folder, exist_ok=True)
        path = os.path.join(self.folder, "library.json")
        with open(path + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"items": items}, f, ensure_ascii=False, indent=1)
        os.replace(path + ".tmp", path)

    def _find(self, items, item_id):
        item = next((i for i in items if i["id"] == item_id), None)
        if not item:
            raise LibraryProblem("That file isn't in the Library any more.")
        return item

    # -- looking ---------------------------------------------------------------
    def list(self):
        with self.lock:
            items = self._load()
        return {"items": sorted(items, key=lambda i: i["added"], reverse=True),
                "used": sum(i["size"] for i in items), "limit": HOSTED_LIMIT if self.hosted else None,
                "max_file": MAX_FILE, "kinds": KINDS}

    def open(self, item_id, what):
        """(path, item) of a stored file or its preview."""
        with self.lock:
            item = self._find(self._load(), item_id)
        path = self._thumb(item) if what == "preview" else self._path(item)
        if not os.path.isfile(path):
            raise LibraryProblem("That file is missing from the library folder.")
        return path, item

    # -- adding ----------------------------------------------------------------
    def check(self, name, size):
        """Can this file be added? Asked before any of it is read."""
        stem, ext = clean_name(name)
        if ext not in KIND_OF:
            raise LibraryProblem(f"The Library can't keep {'.' + ext if ext else 'that kind of'} files. It takes pictures, "
                                 "design files (PDF, PSD, AI, EPS and others), text and fonts.")
        if size <= 0:
            raise LibraryProblem("That file is empty.")
        if size > MAX_FILE:
            raise TooBig(f"That file is too big. Each one can be up to {MAX_FILE // MB} MB.")
        with self.lock:
            used = sum(i["size"] for i in self._load())
        if self.hosted and used + size > HOSTED_LIMIT:
            raise TooBig("The Library is full. Delete some files you don't need, then try again.")
        os.makedirs(self.folder, exist_ok=True)
        if shutil.disk_usage(self.folder).free - size < KEEP_FREE:
            raise TooBig("There isn't enough free disk space for that file.")
        return stem or "Untitled", ext

    def add(self, name, size, read, made=None):
        """Store a file. read(n) gives the next bytes, so a big one is never all in memory.
        made: how an AI made it (made_with, prompt), to keep with it."""
        stem, ext = self.check(name, size)
        item = {"id": secrets.token_hex(16), "ext": ext, **(made or {})}
        path = self._path(item)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            with open(path + ".part", "wb") as f:
                left = size
                while left:
                    chunk = read(min(left, 256 * 1024))
                    if not chunk:
                        raise LibraryProblem("The file didn't arrive in full. Try adding it again.")
                    f.write(chunk)
                    left -= len(chunk)
            os.replace(path + ".part", path)
        except BaseException:
            if os.path.exists(path + ".part"):
                os.remove(path + ".part")
            raise
        return self._record(item, stem, path, size)

    def _record(self, item, stem, path, size):
        ext = item["ext"]
        item.update(kind=KIND_OF[ext], size=size, added=time.time())
        dims = picture_size(path)
        if dims:
            item["width"], item["height"] = dims
        if ext in EDITABLE:
            with open(path, encoding="utf-8", errors="replace") as f:
                item["start"] = f.read(160)
        with self.lock:
            items = self._load()
            item["name"] = self._free_name(items, stem, ext)
            self._save(items + [item])
        return {"item": item}

    @staticmethod
    def _free_name(items, stem, ext, but=None):
        taken = {i["name"].lower() for i in items if i["id"] != but}
        name, n = f"{stem}.{ext}", 1
        while name.lower() in taken:
            n += 1
            name = f"{stem} ({n}).{ext}"
        return name

    def add_preview(self, item_id, data):
        if not (data[:8] == b"\x89PNG\r\n\x1a\n" or data[:3] == b"\xff\xd8\xff") or len(data) > MAX_THUMB:
            raise LibraryProblem("That preview can't be used.")
        with self.lock:
            items = self._load()
            item = self._find(items, item_id)
            os.makedirs(os.path.dirname(self._thumb(item)), exist_ok=True)
            with open(self._thumb(item), "wb") as f:
                f.write(data)
            item["preview"] = True
            self._save(items)
        return {"item": item}

    def write_text(self, body, made=None):
        """Make a new text, or save changes to one."""
        text = body.get("text")
        if not isinstance(text, str) or not text.strip():
            raise LibraryProblem("Type some text first.")
        data = text.encode("utf-8", "replace")
        if len(data) > MAX_TEXT:
            raise LibraryProblem("That text is too long to keep here. Add it as a file instead.")
        if not body.get("id"):
            stem = re.sub(r"\.(txt|md)$", "", str(body.get("name") or ""), flags=re.I)
            stem = clean_name((stem or " ".join(text.split())[:40]) + ".txt")[0] or "Text"
            sent = [data]
            return self.add(stem + ".txt", len(data), lambda n: self._take(sent, n), made=made)
        with self.lock:
            items = self._load()
            item = self._find(items, body["id"])
            if item["ext"] not in EDITABLE:
                raise LibraryProblem("Only plain text can be changed here.")
            path = self._path(item)
            with open(path + ".part", "wb") as f:
                f.write(data)
            os.replace(path + ".part", path)
            item["size"], item["start"] = len(data), text[:160]
            self._save(items)
        return {"item": item}

    @staticmethod
    def _take(sent, n):
        out, sent[0] = sent[0][:n], sent[0][n:]
        return out

    # -- changing --------------------------------------------------------------
    def rename(self, body):
        with self.lock:
            items = self._load()
            item = self._find(items, body.get("id"))
            name = str(body.get("name") or "").strip()
            if name.lower().endswith("." + item["ext"]):
                name = name[:-len(item["ext"]) - 1]
            stem = clean_name(name + "." + item["ext"])[0]
            if not stem:
                raise LibraryProblem("Type a name first.")
            item["name"] = self._free_name(items, stem, item["ext"], but=item["id"])
            self._save(items)
        return {"item": item}

    def delete(self, body):
        ids = set(body.get("ids") or [])
        with self.lock:
            items = self._load()
            gone = [i for i in items if i["id"] in ids]
            self._save([i for i in items if i["id"] not in ids])
            for item in gone:
                for path in (self._path(item), self._thumb(item)):
                    if os.path.exists(path):
                        os.remove(path)
        return {"deleted": len(gone)}
