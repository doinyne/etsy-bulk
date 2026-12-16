#!/usr/bin/env python3
"""
The BatchwiseLab logo: one drawing, every version of it.

    python tools/brand.py

Change the pixels here and run it again. It writes web/brand.js (used by the app),
web/logo.svg (browser tab), web/wordmark.svg (log-on and privacy pages) and
web/apple-touch-icon.png (the icon on a phone's home screen).
"""
import os
import struct
import zlib

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")

COLOURS = {"K": "#000000", "L": "#dff4ff", "A": "#ffb627", "S": "#3a2208"}
FLASK = """
................
.....KKKKKK.....
.....KLLLLK.....
......KLLK......
......KLLK......
......KLLK......
.....KLLLLK.....
.....KLLLLK.....
....KAAAAAAK....
...KAASSAAAAK...
...KAASAAASAK...
..KAAAAAAASSAK..
..KASSAASAAAAK..
.KAAASAASSAASAK.
.KAAAAAAAAAAAAK.
..KKKKKKKKKKKK..
""".split()

# 7 pixels tall, with the rows separated by spaces
LETTERS = {
    "B": "####. #...# #...# ####. #...# #...# ####.",
    "L": "#.... #.... #.... #.... #.... #.... #####",
    "a": "..... ..... .###. ....# .#### #...# .####",
    "b": "#.... #.... ####. #...# #...# #...# ####.",
    "c": "..... ..... .#### #.... #.... #.... .####",
    "e": "..... ..... .###. #...# ##### #.... .####",
    "h": "#.... #.... ####. #...# #...# #...# #...#",
    "i": "# . # # # # #",
    "s": "..... ..... .#### #.... .###. ....# ####.",
    "t": ".#.. .#.. #### .#.. .#.. .#.. ..##",
    "w": "..... ..... #...# #...# #.#.# #.#.# .#.#.",
}


def runs(rows, x0=0):
    """Rows of characters -> (x, y, width, character), joining neighbours."""
    out = []
    for y, row in enumerate(rows):
        x = 0
        while x < len(row):
            end = x
            while end < len(row) and row[end] == row[x]:
                end += 1
            if row[x] != ".":
                out.append((x0 + x, y, end - x, row[x]))
            x = end
    return out


def svg(width, height, inner, extra=""):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'shape-rendering="crispEdges"{extra}>{inner}</svg>')


def flask(outline=False):
    shapes = "".join(f'<rect x="{x}" y="{y}" width="{w}" height="1" fill="{COLOURS[c]}"/>'
                     for x, y, w, c in runs(FLASK))
    if not outline:
        return svg(16, 16, shapes, ' aria-hidden="true"')
    # a white edge, so the black lines show up on a black screen
    edge = "".join(f'<rect x="{x - .6:g}" y="{y - .6:g}" width="{w + 1.2:g}" height="2.2" fill="#fff"/>'
                   for x, y, w, _ in runs(FLASK))
    return svg(16, 16, edge + shapes, ' aria-hidden="true" overflow="visible"')


def wordmark(main="currentColor", lab=None):
    parts, x = [], 0
    for word in ("Batchwise", "Lab"):
        path = ""
        for letter in word:
            rows = LETTERS[letter].split()
            path += "".join(f"M{a} {b}h{w}v1h-{w}z" for a, b, w, _ in runs(rows, x))
            x += len(rows[0]) + 1
        colour = f' fill="{main}"' if word == "Batchwise" else (f' fill="{lab}"' if lab else ' class="lab"')
        parts.append(f'<path{colour} d="{path}"/>')
    return svg(x - 1, 7, "".join(parts), ' class="wordmark" role="img" aria-label="BatchwiseLab"')


def png(size=180, scale=9, background="#c0c0c0"):
    """The flask in the middle of a plain square; phones round the corners themselves."""
    rgb = lambda c: bytes.fromhex(c[1:])
    edge = (size - 16 * scale) // 2
    data = b""
    for y in range(size):
        data += b"\0"
        for x in range(size):
            gx, gy = (x - edge) // scale, (y - edge) // scale
            c = FLASK[gy][gx] if 0 <= gx < 16 and 0 <= gy < 16 else "."
            data += rgb(background if c == "." else COLOURS[c])
    chunk = lambda kind, body: (struct.pack(">I", len(body)) + kind + body +
                                struct.pack(">I", zlib.crc32(kind + body)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(data, 9)) + chunk(b"IEND", b""))


def files():
    return {
        "brand.js": ("/* Made by tools/brand.py: change the logo there, not here. */\n"
                     f"window.BRAND = {{\n  flask: '{flask()}',\n  flaskOutlined: '{flask(True)}',\n"
                     f"  wordmark: '{wordmark()}',\n}};\n").encode(),
        "logo.svg": flask().encode(),
        "wordmark.svg": wordmark("#000", "#8a5200").encode(),
        "apple-touch-icon.png": png(),
    }


if __name__ == "__main__":
    for name, data in files().items():
        with open(os.path.join(WEB, name), "wb") as f:
            f.write(data)
        print("wrote web/" + name)
