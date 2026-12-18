#!/usr/bin/env python3
"""
The BatchwiseLab logo: one drawing, every version of it.

    python tools/brand.py

Change the drawings here and run it again. It writes web/brand.js (used by the app),
web/logo.svg (browser tab), web/wordmark.svg (the Classic look's pixel name) and
web/apple-touch-icon.png (the icon on a phone's home screen).

The tab and home-screen icon is a cream "B" from Crimson Text SemiBold (SIL Open Font
License, in web/fonts/) on forest green. The pixel flask stays inside the Classic look.
"""
import os
import re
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

# The tab icon: the outline of Crimson Text SemiBold's "B", in the font's own units
# (1024 to the em, y upwards), taken from web/fonts/crimson-text-600.woff2 with fontTools.
GREEN, CREAM = "#0F4027", "#EBCFAD"
B_PATH = ("M30 -3Q27 0 27 13Q27 30 30 30Q39 30 53.5 33.0Q68 36 81.5 41.0Q95 46 97 52Q104 72 104 143V521Q104 582 97 603"
          "Q95 611 82.5 616.5Q70 622 54.5 625.0Q39 628 29 628Q25 628 25 643Q25 657 29 661Q95 658 162 658L248 659H308"
          "Q383 659 450 623Q484 604 505.5 569.0Q527 534 527 488Q527 453 506 421Q485 390 466.5 377.5Q448 365 435 360"
          "Q427 357 431 354Q456 350 485.5 327.5Q515 305 537.0 269.0Q559 233 559 187Q559 130 527.5 87.5Q496 45 439.0 22.5"
          "Q382 0 305 0L163 1ZM277 372Q314 372 333 378Q406 394 406 476Q406 611 291 611Q245 611 227 606Q219 604 219 595"
          "L217 499V382Q217 372 277 372ZM293 50Q315 50 336.0 54.5Q357 59 382 71Q406 82 421.5 109.5Q437 137 437 176"
          "Q437 240 401.5 281.5Q366 323 287 323Q273 323 257.5 321.5Q242 320 225 318Q217 313 217 298V112Q217 71 229 60"
          "Q242 50 293 50Z")
B_CENTRE, B_SCALE = (292, 329), 1.1  # the middle of the letter, and how big it sits in a 1024 square


def mark():
    """The tab icon: the letter in the middle of a square."""
    cx, cy = B_CENTRE
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 1024" aria-hidden="true">'
            f'<rect width="1024" height="1024" fill="{GREEN}"/>'
            f'<path fill="{CREAM}" transform="translate(512 512) scale({B_SCALE} -{B_SCALE}) translate(-{cx} -{cy})" d="{B_PATH}"/></svg>')


def outlines(steps=8):
    """B_PATH as closed polygons in the 1024 square (y downwards), curves cut into straight steps."""
    cx, cy = B_CENTRE
    at = lambda x, y: (512 + (x - cx) * B_SCALE, 512 - (y - cy) * B_SCALE)
    polys, poly, pos = [], [], (0.0, 0.0)
    for cmd, args in re.findall(r"([MLHVQZ])([^MLHVQZ]*)", B_PATH):
        n = [float(v) for v in args.split()]
        if cmd == "M":
            poly = [n[:2]]; pos = tuple(n[:2])
        elif cmd == "L":
            pos = tuple(n[:2]); poly.append(pos)
        elif cmd == "H":
            pos = (n[0], pos[1]); poly.append(pos)
        elif cmd == "V":
            pos = (pos[0], n[0]); poly.append(pos)
        elif cmd == "Q":
            (x0, y0), (qx, qy), (x1, y1) = pos, n[:2], n[2:4]
            for i in range(1, steps + 1):
                t = i / steps
                poly.append(((1 - t) ** 2 * x0 + 2 * (1 - t) * t * qx + t * t * x1,
                             (1 - t) ** 2 * y0 + 2 * (1 - t) * t * qy + t * t * y1))
            pos = (x1, y1)
        elif cmd == "Z":
            polys.append([at(*pt) for pt in poly])
    return polys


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


def wordmark():
    path, x = "", 0
    for letter in "BatchwiseLab":
        rows = LETTERS[letter].split()
        path += "".join(f"M{a} {b}h{w}v1h-{w}z" for a, b, w, _ in runs(rows, x))
        x += len(rows[0]) + 1
    return svg(x - 1, 7, f'<path fill="{COLOURS["A"]}" d="{path}"/>',
               ' class="wordmark" role="img" aria-label="BatchwiseLab"')


def png(size=180, samples=4):
    """The tab icon as a picture, for a phone's home screen (phones round the corners themselves)."""
    rgb = lambda c: bytes.fromhex(c[1:])
    green, cream = rgb(GREEN), rgb(CREAM)
    edges = [(a, b) for poly in outlines() for a, b in zip(poly, poly[1:] + poly[:1])]
    k = size / 1024
    cover = [[0] * size for _ in range(size)]
    for row in range(size * samples):  # several lines through each row of pixels, filled even-odd
        y = (row + 0.5) / samples / k
        xs = sorted(x0 + (y - y0) * (x1 - x0) / (y1 - y0) for (x0, y0), (x1, y1) in edges if (y0 <= y) != (y1 <= y))
        for left, right in zip(xs[::2], xs[1::2]):
            for sub in range(int(left * k * samples + 0.5), int(right * k * samples + 0.5)):
                cover[row // samples][min(sub // samples, size - 1)] += 1
    full = samples * samples
    data = b""
    for line in cover:
        data += b"\0" + b"".join(bytes(round(g + (c - g) * n / full) for g, c in zip(green, cream)) for n in line)
    chunk = lambda kind, body: (struct.pack(">I", len(body)) + kind + body +
                                struct.pack(">I", zlib.crc32(kind + body)))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) +
            chunk(b"IDAT", zlib.compress(data, 9)) + chunk(b"IEND", b""))


def files():
    return {
        "brand.js": ("/* Made by tools/brand.py: change the logo there, not here. */\n"
                     f"window.BRAND = {{\n  flask: '{flask()}',\n  flaskOutlined: '{flask(True)}',\n"
                     f"  wordmark: '{wordmark()}',\n}};\n").encode(),
        "logo.svg": mark().encode(),
        "wordmark.svg": wordmark().encode(),
        "apple-touch-icon.png": png(),
    }


if __name__ == "__main__":
    for name, data in files().items():
        with open(os.path.join(WEB, name), "wb") as f:
            f.write(data)
        print("wrote web/" + name)
