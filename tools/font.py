#!/usr/bin/env python3
"""Pixel font -> FONT.BIN, the game's text font (DrawText, docs/text.md).

Usage:
    python3 tools/font.py FONT.otf [--out build/FONT.BIN] [--preview out.png]
                          [--title build/TITLE.BIN [--style gold|blue]
                           [--title-preview out.png]]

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

--title also writes TITLE.BIN, the large title font (DrawTitle,
docs/text.md): each 8x8 glyph doubled to 16x16, filled with a colour
gradient (STYLES: four 4-row bands, top to bottom) and outlined, light
where the outline is above or left of the letter, dark below or right.
Cells are TITLE_W x TITLE_H pixels; letters advance TITLE_ADV bytes, so
neighbouring cells overlap on their transparent right edge. Only colours
that are the same in every palette the game uses (not 0, 4 or E):
    0  'TF'       magic
    2  first char (32)
    3  count      (64)
    4  cell width in bytes (TITLE_W / 2)
    5  rows       (TITLE_H)
    6  count words: each glyph's offset in the file (0 = blank glyph)
    ...glyphs: per row, per word of the row: mask word, then data word
       (mask nibble $F = transparent; draw: screen AND mask OR data)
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


# Title font (TITLE.BIN)
TITLE_W, TITLE_H = 20, 18       # cell, pixels (the letter is 18 x 18 at (0, 0))
TITLE_ADV = 9                   # bytes (18 pixels) from one letter to the next
STYLES = {                      # body bands (4 rows each), light outline, dark outline
    "gold": ([0xF, 0x9, 0x8, 0xA], 0x6, 0x1),
    "blue": ([0xF, 0xF, 0xB, 0x3], 0x2, 0x1),
}
# tools/SpaceHarrier.gpl, for the preview
PALETTE = [(0, 0, 0), (0, 0, 0), (68, 102, 102), (68, 68, 153), (238, 238, 170), (0, 153, 34),
           (102, 68, 0), (102, 153, 153), (221, 153, 68), (255, 221, 68), (221, 68, 0),
           (102, 153, 221), (0, 221, 68), (0, 102, 34), (170, 170, 85), (255, 255, 255)]


def title_glyph(rows, style):
    """An 8x8 glyph -> TITLE_H rows of TITLE_W colour indices (0 = transparent)."""
    bands, light, dark = STYLES[style]
    body = [[False] * TITLE_W for _ in range(TITLE_H)]
    for y in range(8):
        for x in range(8):
            if rows[y][x]:
                for dy in (0, 1):
                    for dx in (0, 1):
                        body[1 + 2 * y + dy][1 + 2 * x + dx] = True
    out = [[0] * TITLE_W for _ in range(TITLE_H)]
    for y in range(TITLE_H):
        for x in range(TITLE_W):
            if body[y][x]:
                out[y][x] = bands[min((y - 1) // 4, 3)]
                continue
            near = [(dx, dy) for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                    if 0 <= y + dy < TITLE_H and 0 <= x + dx < TITLE_W and body[y + dy][x + dx]]
            if near:
                # the letter is above or left of this pixel: it's the shadow side
                out[y][x] = dark if any(dx <= 0 and dy <= 0 for dx, dy in near) else light
    return out


def pack_title(glyphs, style):
    head = 6 + 2 * COUNT
    offs, data = [], bytearray()
    for rows in glyphs:
        if not any(any(r) for r in rows):
            offs.append(0)
            continue
        offs.append(head + len(data))
        for r in title_glyph(rows, style):
            for x in range(0, TITLE_W, 4):        # 4 pixels per word
                px = r[x:x + 4]
                b = [(px[0] << 4) | px[1], (px[2] << 4) | px[3]]
                m = [(0xF0 if not px[0] else 0) | (0x0F if not px[1] else 0),
                     (0xF0 if not px[2] else 0) | (0x0F if not px[3] else 0)]
                data += bytes(m) + bytes(b)
    out = bytearray(b"TF" + bytes([FIRST, COUNT, TITLE_W // 2, TITLE_H]))
    for o in offs:
        out += o.to_bytes(2, "little")
    return bytes(out + data)


def title_preview(glyphs, style, path, text="STAGE 1 ABCDEFGHIJKLMNOPQRSTUVWXYZ 0123456789!?", z=3):
    from PIL import Image
    per = 16
    lines = [text[i:i + per] for i in range(0, len(text), per)]
    w = (per * TITLE_ADV * 2 + TITLE_W) * z
    im = Image.new("RGB", (w, (len(lines) * (TITLE_H + 4) + 4) * z), (102, 153, 221))
    px = im.load()
    for li, line in enumerate(lines):
        for ci, ch in enumerate(line):
            c = ord(ch.upper()) - FIRST
            if not 0 <= c < COUNT:
                continue
            g = title_glyph(glyphs[c], style)
            for y in range(TITLE_H):
                for x in range(TITLE_W):
                    if g[y][x]:
                        for zy in range(z):
                            for zx in range(z):
                                px[(4 + ci * TITLE_ADV * 2 + x) * z + zx,
                                   (4 + li * (TITLE_H + 4) + y) * z + zy] = PALETTE[g[y][x]]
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
    if "--title" in args:
        tout = args[args.index("--title") + 1]
        style = args[args.index("--style") + 1] if "--style" in args else "gold"
        if style not in STYLES:
            raise SystemExit(f"--style: one of {', '.join(STYLES)}")
        tdata = pack_title(glyphs, style)
        open(tout, "wb").write(tdata)
        print(f"title font ({style}, {TITLE_W}x{TITLE_H} cells) -> {tout} ({len(tdata)} bytes)")
        if "--title-preview" in args:
            title_preview(glyphs, style, args[args.index("--title-preview") + 1])


if __name__ == "__main__":
    main()
