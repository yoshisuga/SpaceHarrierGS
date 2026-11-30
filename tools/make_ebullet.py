#!/usr/bin/env python3
"""Build the enemy-bullet sprite set by spinning and scaling the player shot.

Usage: python3 tools/make_ebullet.py --src PIC/TIR.SHP --out build/EBULLET.SHP
                                     [--preview build/ebullet.png] [--table]

Reads the player shot's largest frame (Tbl_Tir frame 0: 16 bytes x 14 rows)
from the user's TIR.SHP and writes a shape file for the enemy bullets.
Run by build.sh, so the derived art stays in build/ (not in the repo).

Layout (45 frames, TABLE_ROUT entries 209-253):
  depths 0-5:   6 frames each, the shot rotated 0..150 degrees in 30-degree
                steps (it looks the same after half a turn, so the engine
                loops them for a continuous spin); frame = depth*6 + spin
  depths 6-14:  1 frame each, unrotated (tiny at that distance)
Sizes follow the perspective table (Decalage_Y), with depth 0 at SCALE0 x
the shot. Each rotating size uses one box that fits every angle. Pixels are
rotated in screen proportions (SHR pixels are ~1.2x taller than wide).

--table prints Tbl_Fire and the Shape_Hauteur heights for App.Main.s; they
depend only on the sizes, which are fixed by the source frame's dimensions.
"""
import argparse
import math
import struct

DECALAGE = [56, 44, 34, 28, 22, 18, 15, 12, 10, 8, 6, 5, 4, 3, 2, 1]
SRC_ROWS, SRC_BYTES = 14, 16          # Tbl_Tir frame 0
SCALE0 = 1.25                         # enemy bullets a bit bigger than the shot
SPIN_DEPTHS = 6                       # depths 0-5 spin
SPIN_FRAMES = 6
LAST_DEPTH = 14
TRANSPARENT = 0xE
ASPECT = 1.2
PREVIEW = {0x0: (0, 0, 0), 0x1: (0, 0, 0), 0x8: (221, 153, 68), 0x9: (255, 221, 68),
           0xA: (221, 68, 0), 0xF: (255, 255, 255), TRANSPARENT: (200, 170, 238)}


def load_shot(path):
    d = open(path, "rb").read()
    rows = []
    for y in range(SRC_ROWS):
        line = d[4 + y * SRC_BYTES:4 + (y + 1) * SRC_BYTES]
        rows.append([n for b in line for n in (b >> 4, b & 15)])
    return rows


def frame_size(scale, rotating):
    w0, h0 = SRC_BYTES * 2, SRC_ROWS
    if rotating:
        diag = math.hypot(w0, h0 * ASPECT) * scale        # physical units
        w, h = diag, diag / ASPECT
    else:
        w, h = w0 * scale, h0 * scale
    # even byte widths (multiples of 4 pixels): a 9-byte-wide frame compiled
    # into code that crashed the machine; even widths are safe
    return max(4, int(math.ceil(w / 4)) * 4), max(2, int(math.ceil(h)))


def render(src, scale, angle, w, h):
    sw, sh = len(src[0]), len(src)
    ca, sa = math.cos(-angle), math.sin(-angle)
    out = []
    for y in range(h):
        row = []
        for x in range(w):
            votes = {}
            for oy in (0.25, 0.75):                # 2x2 supersampling
                for ox in (0.25, 0.75):
                    px = (x + ox - w / 2)
                    py = (y + oy - h / 2) * ASPECT
                    ux = (px * ca - py * sa) / scale
                    uy = (px * sa + py * ca) / scale
                    sx = int(math.floor(ux + sw / 2))
                    sy = int(math.floor(uy / ASPECT + sh / 2))
                    c = src[sy][sx] if 0 <= sx < sw and 0 <= sy < sh else TRANSPARENT
                    votes[c] = votes.get(c, 0) + 1
            solid = {c: n for c, n in votes.items() if c != TRANSPARENT}
            # keep thin details: any solid sample wins when shrinking
            if solid and (sum(solid.values()) >= 2 or scale < 1):
                row.append(max(solid, key=solid.get))
            else:
                row.append(TRANSPARENT)
        out.append(row)
    return out


def layout():
    """[(depth, spin index or None, scale, angle, w, h)] in TABLE_ROUT order."""
    frames = []
    for d in range(SPIN_DEPTHS):
        scale = SCALE0 * DECALAGE[d] / DECALAGE[0]
        w, h = frame_size(scale, True)
        for k in range(SPIN_FRAMES):
            frames.append((d, k, scale, k * math.pi / SPIN_FRAMES, w, h))
    for d in range(SPIN_DEPTHS, LAST_DEPTH + 1):
        scale = SCALE0 * DECALAGE[d] / DECALAGE[0]
        w, h = frame_size(scale, False)
        frames.append((d, None, scale, 0.0, w, h))
    return frames


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src")
    ap.add_argument("--out")
    ap.add_argument("--preview")
    ap.add_argument("--table", action="store_true")
    a = ap.parse_args()
    frames = layout()
    table, off = [], 0
    for d, k, scale, angle, w, h in frames:
        table.append((off, h, w // 2, d, k))
        off += (w // 2) * h
    if a.table:
        print("Tbl_Fire")
        for o, h, wb, d, k in table:
            what = f"depth {d} spin {k}" if k is not None else f"depth {d}"
            print(f"            da     {o},{h},{wb}{' ' * max(1, 14 - len(f'{o},{h},{wb}'))}; {what}: {wb * 2}x{h}")
        print("; Shape_Hauteur (entries 209-253):")
        hs = [h for _, h, _, _, _ in table]
        for i in range(0, len(hs), 16):
            print("            dfb    " + ",".join(str(x) for x in hs[i:i + 16]))
        print(f"; {len(frames)} frames, {off} bytes of pixel data")
    if not a.src:
        return
    src = load_shot(a.src)
    rendered = [render(src, scale, angle, w, h) for _, _, scale, angle, w, h in frames]
    data = bytearray()
    for rows in rendered:
        for row in rows:
            for x in range(0, len(row), 2):
                data.append((row[x] << 4) | row[x + 1])
    if a.out:
        with open(a.out, "wb") as f:
            f.write(struct.pack("<4x") + data)
    if a.preview:
        from PIL import Image
        pad = 3
        pw = sum(len(r[0]) for r in rendered) + pad * (len(rendered) + 1)
        ph = max(len(r) for r in rendered) + 2 * pad
        img = Image.new("RGB", (pw, ph), (60, 60, 60))
        x0 = pad
        for rows in rendered:
            for y, row in enumerate(rows):
                for x, c in enumerate(row):
                    img.putpixel((x0 + x, pad + y), PREVIEW.get(c, (128, 128, 128)))
            x0 += len(rows[0]) + pad
        img.resize((pw * 3, ph * 3), Image.NEAREST).save(a.preview)


if __name__ == "__main__":
    main()
