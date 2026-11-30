#!/usr/bin/env python3
"""Generate the enemy-bullet sprite set (original procedural art).

Usage: python3 tools/make_ebullet.py [--style pill|fireball]   (default pill)

Styles:
  pill      a two-tone capsule with a black outline, spinning end over end
            (6 frames cover a full turn, 60 degrees apart, played in a loop;
            the two colours mean it only repeats after a full turn)
  fireball  a flaming ball with rotating flame tongues

Writes:
  assets/PIC/EBULLET.SHP    shape file: 4-byte header + frames (4bpp nibbles)
  assets/ebullet_<style>.png preview of all frames (palette colours, 4x)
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
import sys

from PIL import Image

DECALAGE = [56, 44, 34, 28, 22, 18, 15, 12, 10, 8, 6, 5, 4, 3, 2, 1]
W0, H0 = 40, 32                 # depth-0 size: pixels x rows (~round on SHR)
ANIM = 6
TRANSPARENT = 0xE
PALETTE = {0xF: (255, 255, 255), 0x9: (255, 221, 68), 0x8: (221, 153, 68),
           0xA: (221, 68, 0), 0x1: (0, 0, 0),
           TRANSPARENT: (200, 170, 238)}   # E shown as sky
ASPECT = 1.2        # SHR 320x200 pixels are ~1.2x taller than wide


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


def draw_pill(w, h, angle, detail):
    """Capsule spinning in the screen plane: angle 0 = horizontal."""
    # physical units: x in pixels, y in pixels * ASPECT
    cx, cy = w / 2, h * ASPECT / 2
    span = min(w, h * ASPECT)                 # fits any rotation
    r = span * 0.20                           # capsule radius
    half = span * 0.5 - r - 0.5               # half the core segment length
    dx, dy = math.cos(angle), math.sin(angle)
    rows = []
    for y in range(h):
        row = []
        for x in range(w):
            px, py = x + 0.5 - cx, (y + 0.5) * ASPECT - cy
            t = max(-half, min(half, px * dx + py * dy))   # along the axis
            qx, qy = px - t * dx, py - t * dy              # off the axis
            d = math.hypot(qx, qy)
            if d > r:
                row.append(TRANSPARENT)
                continue
            if detail and d > r - 1.1:
                row.append(0x1)                            # outline
                continue
            side = px * dx + py * dy                       # which half
            up = -(qx * -dy + qy * dx) if detail else 0    # toward the light
            if side < 0:
                row.append(0x8 if up > r * 0.35 else 0xA)  # red half
            else:
                row.append(0xF if up > r * 0.35 else 0x9)  # bright half
        rows.append(row)
    return rows


def main():
    style = "pill"
    if "--style" in sys.argv:
        style = sys.argv[sys.argv.index("--style") + 1]
    if style not in ("pill", "fireball"):
        sys.exit("style must be pill or fireball")
    root = os.path.join(os.path.dirname(__file__), "..")
    frames = []
    for i, (w, h) in enumerate(sizes()):
        if style == "pill":
            # depth 0: 6 frames = a full turn (two-tone: repeats every 360 deg);
            # farther sizes: a diagonal pill, outline only where it fits
            angle = i * 2 * math.pi / ANIM if i < ANIM else math.pi / 4
            frames.append(draw_pill(w, h, angle, detail=w >= 10))
        elif i < ANIM:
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
    shp = os.path.join(root, "assets", "PIC", "EBULLET.SHP")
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
    img.save(os.path.join(root, "assets", f"ebullet_{style}.png"))

    print(f"; {shp}: {len(data) + 4} bytes, {len(frames)} frames")
    print("Tbl_Fire")
    for i, (off, h, wb) in enumerate(table):
        what = f"anim {i} (depth 0)" if i < ANIM else f"depth {i - ANIM + 1}"
        print(f"            da     {off},{h},{wb}{' ' * max(1, 14 - len(f'{off},{h},{wb}'))}; {what}: {wb * 2}x{h}")
    print("; Shape_Hauteur, fireball (entries 209-228):")
    print("            dfb    " + ",".join(str(h) for h in heights))


if __name__ == "__main__":
    main()
