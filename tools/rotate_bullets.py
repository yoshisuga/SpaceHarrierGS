#!/usr/bin/env python3
"""Generate rotated + color-cycled bullet sprite variants.

Full rotation using symmetry of oval shape:
  Frame 0:   0° (horizontal)
  Frame 1:  30°
  Frame 2:  60°
  Frame 3:  90° (vertical)
  Frame 4: 120° = horizontal mirror of 60°
  Frame 5: 150° = horizontal mirror of 30°

For large sprites (depth 0-3): 6 rotation frames with color cycling.
For small sprites (depth 4+): 1 static frame only (rotation imperceptible).

Sprite layout: [rot0_d0..rot5_d0, rot0_d1..rot5_d1, ..., rot0_d3..rot5_d3, d4, d5, ..., d10]
  = 6×4 + 7 = 31 sprites
"""

from PIL import Image
import os
import math

SRC_DIR = 'tir_sprites'
OUT_DIR = 'tir_anim_sprites'
NUM_DEPTHS = 11
ANIM_FRAMES = 6       # rotation frames for large sprites
ANIM_DEPTH_MAX = 3     # depths 0-3 get rotation, 4+ get static

TRANSPARENT = (255, 0, 255)
SAGE = (170, 170, 85)        # FTA's background color (palette $E)

# Rotation angles for frames 0-3 (frames 4-5 are mirrors)
ANGLES = [0, 30, 60, 90]

# Color cycle maps (6 cycles for 6 frames)
PALETTE_COLORS = {
    'E': (170, 170, 85),
    'A': (221, 68, 0),
    '8': (221, 153, 68),
    '9': (255, 221, 68),
    'F': (255, 255, 255),
}

def make_cycle(edge, outer, mid, inner, center):
    """Build color remap dict from role assignments."""
    P = PALETTE_COLORS
    return {
        P['E']: P[edge],
        P['A']: P[outer],
        P['8']: P[mid],
        P['9']: P[inner],
        P['F']: P[center],
    }

COLOR_CYCLES = [
    make_cycle('E', 'A', '8', '9', 'F'),  # frame 0: original
    make_cycle('E', '9', 'F', '8', 'A'),  # frame 1: shift 1
    make_cycle('E', 'F', 'A', '8', '9'),  # frame 2: shift 2
    make_cycle('E', '8', '9', 'F', 'A'),  # frame 3: shift 3
    make_cycle('E', 'A', 'F', '9', '8'),  # frame 4: shift 4
    make_cycle('E', '9', '8', 'A', 'F'),  # frame 5: shift 5
]

PALETTE = [
    (255, 0, 255),
    (170, 170, 85),
    (221, 68, 0),
    (221, 153, 68),
    (255, 221, 68),
    (255, 255, 255),
]


def nearest_palette(rgb):
    best, best_d = None, 999999
    for p in PALETTE:
        d = sum((a - b) ** 2 for a, b in zip(rgb, p))
        if d < best_d:
            best_d, best = d, p
    return best


def canvas_size(w, h):
    diag = math.ceil(math.sqrt(w * w + h * h))
    return ((diag + 3) // 4) * 4


def flood_fill_bg(img):
    """Flood-fill sage background from edges, converting to magenta.
    Preserves sage pixels that are part of the sprite edge ring."""
    w, h = img.size
    out = img.copy()
    visited = set()
    stack = []
    # Seed from all edge pixels that are sage
    for x in range(w):
        for y in [0, h - 1]:
            if out.getpixel((x, y))[:3] == SAGE:
                stack.append((x, y))
    for y in range(h):
        for x in [0, w - 1]:
            if out.getpixel((x, y))[:3] == SAGE:
                stack.append((x, y))
    while stack:
        x, y = stack.pop()
        if (x, y) in visited:
            continue
        if x < 0 or x >= w or y < 0 or y >= h:
            continue
        if out.getpixel((x, y))[:3] != SAGE:
            continue
        visited.add((x, y))
        out.putpixel((x, y), TRANSPARENT)
        stack.extend([(x+1,y), (x-1,y), (x,y+1), (x,y-1)])
    return out


def expand_canvas(img, sz):
    w, h = img.size
    # First convert sage background to magenta (flood-fill from edges)
    clean = flood_fill_bg(img)
    out = Image.new('RGB', (sz, sz), TRANSPARENT)
    ox, oy = (sz - w) // 2, (sz - h) // 2
    for y in range(h):
        for x in range(w):
            out.putpixel((x + ox, y + oy), clean.getpixel((x, y))[:3])
    return out


def rotate_sprite(img, angle_deg):
    if angle_deg == 0:
        return img.copy()
    w, h = img.size
    cx, cy = w / 2, h / 2
    out = Image.new('RGB', (w, h), TRANSPARENT)
    rad = math.radians(-angle_deg)
    cos_a, sin_a = math.cos(rad), math.sin(rad)
    for y in range(h):
        for x in range(w):
            sx = cos_a * (x - cx) + sin_a * (y - cy) + cx
            sy = -sin_a * (x - cx) + cos_a * (y - cy) + cy
            si, sj = int(round(sx)), int(round(sy))
            if 0 <= si < w and 0 <= sj < h:
                out.putpixel((x, y), img.getpixel((si, sj))[:3])
            else:
                out.putpixel((x, y), TRANSPARENT)
    return out


def hmirror(img):
    """Horizontal mirror (flip left-right)."""
    w, h = img.size
    out = Image.new('RGB', (w, h), TRANSPARENT)
    for y in range(h):
        for x in range(w):
            out.putpixel((x, y), img.getpixel((w - 1 - x, y))[:3])
    return out


def snap_to_palette(img):
    out = img.copy()
    for y in range(out.height):
        for x in range(out.width):
            rgb = out.getpixel((x, y))[:3]
            if rgb == TRANSPARENT:
                continue  # preserve magenta as-is
            out.putpixel((x, y), nearest_palette(rgb))
    return out


def apply_color_cycle(img, cycle_map):
    out = img.copy()
    for y in range(out.height):
        for x in range(out.width):
            rgb = out.getpixel((x, y))[:3]
            if rgb in cycle_map:
                out.putpixel((x, y), cycle_map[rgb])
    return out


def trim_transparent(img):
    w, h = img.size
    min_x, min_y, max_x, max_y = w, h, 0, 0
    for y in range(h):
        for x in range(w):
            if img.getpixel((x, y))[:3] != TRANSPARENT:
                min_x, min_y = min(min_x, x), min(min_y, y)
                max_x, max_y = max(max_x, x), max(max_y, y)
    if max_x < min_x:
        return img
    bw, bh = max_x - min_x + 1, max_y - min_y + 1
    tw = ((bw + 3) // 4) * 4
    th = ((bh + 3) // 4) * 4
    cx = max(0, min(min_x - (tw - bw) // 2, w - tw))
    cy = max(0, min(min_y - (th - bh) // 2, h - th))
    out = Image.new('RGB', (tw, th), TRANSPARENT)
    for y in range(th):
        for x in range(tw):
            sx, sy = x + cx, y + cy
            if 0 <= sx < w and 0 <= sy < h:
                out.putpixel((x, y), img.getpixel((sx, sy))[:3])
    return out


def process():
    os.makedirs(OUT_DIR, exist_ok=True)

    idx = 0
    for depth in range(NUM_DEPTHS):
        src_path = os.path.join(SRC_DIR, f'tir_{depth:02d}.png')
        if not os.path.exists(src_path):
            print(f"  WARNING: {src_path} not found, skipping")
            continue

        src = Image.open(src_path).convert('RGB')
        do_rotate = depth <= ANIM_DEPTH_MAX

        if do_rotate:
            # Expand canvas for rotation
            sz = canvas_size(src.width, src.height)
            expanded = expand_canvas(src, sz)

            # Generate 4 base rotations (0°, 30°, 60°, 90°)
            rotated = []
            for angle in ANGLES:
                r = rotate_sprite(expanded, angle)
                r = snap_to_palette(r)
                rotated.append(r)

            # Frame 4 = hmirror of frame 2 (60° → 120°)
            # Frame 5 = hmirror of frame 1 (30° → 150°)
            rotated.append(snap_to_palette(hmirror(rotated[2])))
            rotated.append(snap_to_palette(hmirror(rotated[1])))

            for frame in range(ANIM_FRAMES):
                recolored = apply_color_cycle(rotated[frame], COLOR_CYCLES[frame])
                trimmed = trim_transparent(recolored)

                out_name = f'tir_anim_{idx:02d}.png'
                os.path.join(OUT_DIR, out_name)
                trimmed.save(os.path.join(OUT_DIR, out_name))

                angle_label = [' 0°', ' 30°', ' 60°', ' 90°', '120°', '150°'][frame]
                mirror_tag = ' (mirror)' if frame >= 4 else ''
                print(f'  [{idx:2d}] depth {depth}, frame {frame} (rot {angle_label}{mirror_tag},'
                      f' cycle {frame}) -> {out_name} ({trimmed.width}x{trimmed.height})')
                idx += 1
        else:
            # Static: just 1 frame, flood-fill sage background to magenta
            converted = flood_fill_bg(src)
            trimmed = trim_transparent(converted)
            out_name = f'tir_anim_{idx:02d}.png'
            trimmed.save(os.path.join(OUT_DIR, out_name))
            print(f'  [{idx:2d}] depth {depth}, static -> {out_name} ({trimmed.width}x{trimmed.height})')
            idx += 1

    n_anim = (ANIM_DEPTH_MAX + 1) * ANIM_FRAMES
    n_static = NUM_DEPTHS - ANIM_DEPTH_MAX - 1
    print(f'\nGenerated {idx} sprites in {OUT_DIR}/')
    print(f'  Depths 0-{ANIM_DEPTH_MAX}: {ANIM_FRAMES} rotation frames each = {n_anim} sprites')
    print(f'  Depths {ANIM_DEPTH_MAX+1}-{NUM_DEPTHS-1}: 1 static frame each = {n_static} sprites')
    print(f'  Total: {n_anim + n_static} sprites')
    print(f'\nNote: animation system needs custom lookup for this layout.')
    print(f'  depth <= {ANIM_DEPTH_MAX}: shape = base + depth*{ANIM_FRAMES} + (frame % {ANIM_FRAMES})')
    print(f'  depth >  {ANIM_DEPTH_MAX}: shape = base + {n_anim} + (depth - {ANIM_DEPTH_MAX + 1})')


if __name__ == '__main__':
    process()
