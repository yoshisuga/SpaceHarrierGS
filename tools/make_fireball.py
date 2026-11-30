#!/usr/bin/env python3
"""Generate the enemy-bullet fireball sprite set (original procedural art).

Usage: python3 tools/make_fireball.py

Writes:
  assets/PIC/FIREBALL.SHP   shape file: 4-byte header + frames (4bpp nibbles)
  assets/fireball.png       preview of all frames (palette colours, 4x)
and prints the Tbl_Fire frame table and Shape_Hauteur heights to paste into
App.Main.s.

Frames (20): 0-5 are a 6-frame animation used at depth 0 (flame tongues
rotate); 6-19 are one size per depth 1-14, scaled like the perspective
table. Colours: F white core, 9 yellow, 8 orange, A red-orange edge
(indices that are the same in sky and ground palettes); E = transparent.
"""
import math
import os
import struct

from PIL import Image

DECALAGE = [56, 44, 34, 28, 22, 18, 15, 12, 10, 8, 6, 5, 4, 3, 2, 1]
W0, H0 = 40, 32                 # depth-0 size: pixels x rows (~round on SHR)
ANIM = 6
TRANSPARENT = 0xE
PALETTE = {0xF: (255, 255, 255), 0x9: (255, 221, 68), 0x8: (221, 153, 68),
           0xA: (221, 68, 0), TRANSPARENT: (200, 170, 238)}   # E shown as sky


def sizes():
    out = [(W0, H0)] * ANIM
    for d in range(1, 15):
        s = DECALAGE[d] / DECALAGE[0]
        w = max(4, int(round(W0 * s / 2)) * 2)
        h = max(3, int(round(H0 * s)))
        out.append((w, h))
    return out


def draw(w, h, phase, tongues):
    """Return rows of palette indices for one fireball frame."""
    rows = []
    for y in range(h):
        row = []
        for x in range(w):
            u = (x + 0.5 - w / 2) / (w / 2)
            v = (y + 0.5 - h / 2) / (h / 2)
            r = math.hypot(u, v)
            a = math.atan2(v, u)
            edge = 0.80 + tongues * (0.16 * math.sin(5 * a + phase)
                                     + 0.06 * math.sin(9 * a - 2 * phase))
            if r > edge:
                row.append(TRANSPARENT)
                continue
            k = r / edge
            row.append(0xF if k < 0.32 else 0x9 if k < 0.56 else 0x8 if k < 0.80 else 0xA)
        rows.append(row)
    return rows


def main():
    root = os.path.join(os.path.dirname(__file__), "..")
    frames = []
    for i, (w, h) in enumerate(sizes()):
        if i < ANIM:
            frames.append(draw(w, h, i * 2 * math.pi / (ANIM * 5), 1.0))
        else:
            tongues = max(0.0, min(1.0, (w - 8) / 24))   # small sizes: plain ball
            frames.append(draw(w, h, 0.0, tongues))
    data = bytearray()
    table, heights = [], []
    for rows in frames:
        w, h = len(rows[0]), len(rows)
        table.append((len(data), h, w // 2))
        heights.append(h)
        for row in rows:
            for x in range(0, w, 2):
                data.append((row[x] << 4) | row[x + 1])
    os.makedirs(os.path.join(root, "assets", "PIC"), exist_ok=True)
    shp = os.path.join(root, "assets", "PIC", "FIREBALL.SHP")
    with open(shp, "wb") as f:
        f.write(struct.pack("<4x") + data)
    # Preview
    pad, scale = 4, 4
    pw = sum(len(r[0]) for r in frames) + pad * (len(frames) + 1)
    ph = max(len(r) for r in frames) + 2 * pad
    img = Image.new("RGB", (pw, ph), (60, 60, 60))
    x0 = pad
    for rows in frames:
        for y, row in enumerate(rows):
            for x, c in enumerate(row):
                img.putpixel((x0 + x, pad + y), PALETTE[c])
        x0 += len(rows[0]) + pad
    img = img.resize((pw * scale, ph * scale), Image.NEAREST)
    img.save(os.path.join(root, "assets", "fireball.png"))

    print(f"; {shp}: {len(data) + 4} bytes, {len(frames)} frames")
    print("Tbl_Fire")
    for i, (off, h, wb) in enumerate(table):
        what = f"anim {i} (depth 0)" if i < ANIM else f"depth {i - ANIM + 1}"
        print(f"            da     {off},{h},{wb}{' ' * max(1, 14 - len(f'{off},{h},{wb}'))}; {what}: {wb * 2}x{h}")
    print("; Shape_Hauteur, fireball (entries 209-228):")
    print("            dfb    " + ",".join(str(h) for h in heights))


if __name__ == "__main__":
    main()
