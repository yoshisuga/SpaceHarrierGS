#!/usr/bin/env python3
"""Backdrops: the 14-row band drawn above the horizon (docs/backdrops.md).

Usage:
    python3 tools/backdrop.py pack backdrops/city.png build/BACK/CITY.BD
    python3 tools/backdrop.py png build/BACK/CITY.BD out.png [--scale 2]
    python3 tools/backdrop.py png MOUNT mountains.png      (FTA's mountains)

A backdrop image is 512 x 14 pixels (or an exact multiple, such as 1024 x 28
at 2x); it wraps around as the player turns. Transparent pixels (alpha below
128, or the colour of the top-left pixel when the image is opaque) show the
sky. Every other pixel takes the nearest of the 13 colours that are the same
on every sky row: palette entries 1-3, 5-13 and 15 (0, 4 and 14 are sky
colours there). Bosses with damage colours change entries 12 and 13.

The packed file is the engine's MOUNT layout: two frames of 14 rows x 256
bytes (2 pixels per byte), the second shifted one pixel left (as in
FTA's MOUNT) for the odd pixel positions: 7168 bytes. The engine draws
frame 2 from the same byte for camera pixel p = 2b + 1 as frame 1 for
p = 2b, so frame 2 must start one pixel further along. Sky is packed as colour 4, not 0 (both
show the sky): a 512-byte block of zeros is stored sparse on the disk
image, and those blocks read back as the boot block, not zeros.
"""
import argparse
import sys

from PIL import Image

ROWS, WIDTH = 14, 512
ROW_BYTES = WIDTH // 2
FRAME = ROWS * ROW_BYTES
SIZE = 2 * FRAME

# Palette 0 (SetupPalettes in App.Main.s), $0RGB
PAL12 = [0x000, 0x000, 0x466, 0x449, 0xADA, 0x092, 0x640, 0x699,
         0xD94, 0xFD4, 0xD40, 0x69D, 0x0D4, 0x062, 0x7A7, 0xFFF]
RGB = [((c >> 8) * 17, ((c >> 4) & 15) * 17, (c & 15) * 17) for c in PAL12]
SAFE = [1, 2, 3, 5, 6, 7, 8, 9, 10, 11, 12, 13, 15]
SKY_PREVIEW = (0x99, 0xBB, 0xEE)
SKY = 4                 # packed sky index (see above)


def nearest(rgb):
    return min(SAFE, key=lambda i: sum((a - b) ** 2 for a, b in zip(rgb, RGB[i])))


def indices(img):
    """512 x 14 list of palette indices (0 = sky) from an image."""
    img = img.convert("RGBA")
    sx, sy = img.width / WIDTH, img.height / ROWS
    if abs(sx - round(sx)) > 1e-6 or abs(sy - round(sy)) > 1e-6 or round(sx) < 1 \
            or round(sx) != round(sy):
        raise SystemExit(f"backdrop must be {WIDTH}x{ROWS} or an exact multiple "
                         f"(this one is {img.width}x{img.height})")
    s = round(sx)
    px = img.load()
    key = None if px[0, 0][3] < 128 else px[0, 0][:3]
    cache, out = {}, []
    for r in range(ROWS):
        row = []
        for x in range(WIDTH):
            c = px[x * s + s // 2, r * s + s // 2]
            if c[3] < 128 or c[:3] == key:
                row.append(0)
            else:
                if c[:3] not in cache:
                    cache[c[:3]] = nearest(c[:3])
                row.append(cache[c[:3]])
        out.append(row)
    return out


def pack(rows):
    def frame(rs):
        d = bytearray(FRAME)
        for r, row in enumerate(rs):
            for b in range(ROW_BYTES):
                hi, lo = row[2 * b] or SKY, row[2 * b + 1] or SKY
                d[r * ROW_BYTES + b] = (hi << 4) | lo
        return d
    shifted = [row[1:] + row[:1] for row in rows]     # one pixel left
    return bytes(frame(rows) + frame(shifted))


def unpack(data):
    """Frame 1 of a packed backdrop (or FTA's MOUNT) as index rows."""
    if len(data) < FRAME:
        raise SystemExit("not a backdrop file")
    return [[(data[r * ROW_BYTES + x // 2] >> (0 if x & 1 else 4)) & 15 for x in range(WIDTH)]
            for r in range(ROWS)]


def to_png(rows, scale=1, sky=SKY_PREVIEW):
    img = Image.new("RGB", (WIDTH, ROWS))
    img.putdata([sky if i in (0, 4, 14) else RGB[i] for row in rows for i in row])
    if scale > 1:
        img = img.resize((WIDTH * scale, ROWS * scale), Image.NEAREST)
    return img


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pack", help="image -> packed backdrop file")
    p.add_argument("image")
    p.add_argument("out")
    q = sub.add_parser("png", help="packed backdrop (or MOUNT) -> PNG")
    q.add_argument("file")
    q.add_argument("out")
    q.add_argument("--scale", type=int, default=1)
    a = ap.parse_args()
    if a.cmd == "pack":
        rows = indices(Image.open(a.image))
        data = pack(rows)
        open(a.out, "wb").write(data)
        used = sorted({i for row in rows for i in row} - {0})
        print(f"{a.image} -> {a.out} ({len(data)} bytes, colours {used})")
    else:
        to_png(unpack(open(a.file, "rb").read()), a.scale).save(a.out)
        print(f"{a.file} -> {a.out}")


if __name__ == "__main__":
    sys.exit(main())
