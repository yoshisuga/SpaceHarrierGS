#!/usr/bin/env python3
"""Pixel font -> FONT.BIN, the game's text font (DrawText, docs/text.md).

Usage:
    python3 tools/font.py FONT.otf [--out build/FONT.BIN] [--preview out.png]

The font must be a pixel font drawn on a square grid (FontStruct fonts
are): it is rendered large, its grid found, and each block sampled, so the
bitmap is exact. Characters 32-95 (space .. '_') go in 8x8 cells;
lowercase letters draw as uppercase; characters the font lacks are blank.

FONT.BIN layout:
    0  'FN'       magic
    2  first char (32)
    3  count      (64)
    4  count x 32 bytes: 8 rows x 4 bytes, pixels as 4-bit masks
       (high nibble = left pixel, $F = ink, 0 = clear)
"""
import os
import sys
from collections import Counter

FIRST, COUNT, CELL = 32, 64, 8
SIZE = 160                       # render size; the grid is found from it


def rasterize(path):
    from PIL import Image, ImageDraw, ImageFont
    f = ImageFont.truetype(path, SIZE)

    def img(ch):
        im = Image.new("L", (SIZE * 2, SIZE * 2), 0)
        ImageDraw.Draw(im).text((SIZE // 4, SIZE // 4), ch, font=f, fill=255)
        return im
    # the font's block size: the shortest common run of ink
    runs = Counter()
    for ch in "AEHMW0258":
        px = img(ch).load()
        for y in range(SIZE * 2):
            r = 0
            for x in range(SIZE * 2):
                if px[x, y] > 128:
                    r += 1
                elif r:
                    runs[r] += 1
                    r = 0
    block = min(r for r, n in runs.items() if n >= 20)
    em = round(SIZE / block)
    if em > CELL:
        raise SystemExit(f"{path}: {em} blocks per em; cells are {CELL}x{CELL}")
    notdef = img("\u0001").tobytes()
    origin = SIZE // 4
    glyphs, missing = [], []
    for c in range(FIRST, FIRST + COUNT):
        ch = chr(c)
        im = img(ch)
        rows = [[0] * CELL for _ in range(CELL)]
        if c != 32 and im.tobytes() == notdef:
            missing.append(ch)
        else:
            px = im.load()
            for y in range(CELL):
                for x in range(CELL):
                    sx, sy = origin + x * block + block // 2, origin + y * block + block // 2
                    rows[y][x] = 1 if px[sx, sy] > 128 else 0
        glyphs.append(rows)
    return glyphs, missing, block


def pack(glyphs):
    out = bytearray(b"FN" + bytes([FIRST, COUNT]))
    for rows in glyphs:
        for r in rows:
            for x in range(0, CELL, 2):
                out.append((0xF0 if r[x] else 0) | (0x0F if r[x + 1] else 0))
    return bytes(out)


def preview(glyphs, path, z=4):
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (16 * (CELL + 2) * z, 4 * (CELL + 2) * z), (40, 40, 60))
    d = ImageDraw.Draw(im)
    for i, rows in enumerate(glyphs):
        ox, oy = (i % 16) * (CELL + 2) * z + z, (i // 16) * (CELL + 2) * z + z
        for y, r in enumerate(rows):
            for x, v in enumerate(r):
                if v:
                    d.rectangle([ox + x * z, oy + y * z, ox + x * z + z - 1, oy + y * z + z - 1],
                                fill=(255, 255, 255))
    im.save(path)


def main():
    args = sys.argv[1:]
    if not args:
        raise SystemExit(__doc__)
    out = args[args.index("--out") + 1] if "--out" in args else "build/FONT.BIN"
    glyphs, missing, block = rasterize(args[0])
    os.makedirs(os.path.dirname(out) or ".", exist_ok=True)
    data = pack(glyphs)
    open(out, "wb").write(data)
    print(f"{args[0]}: {COUNT} glyphs ({block} px blocks at size {SIZE}) -> {out} "
          f"({len(data)} bytes); not in the font: {''.join(missing) or 'none'}")
    if "--preview" in args:
        preview(glyphs, args[args.index("--preview") + 1])


if __name__ == "__main__":
    main()
