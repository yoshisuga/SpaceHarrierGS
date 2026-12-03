#!/usr/bin/env python3
"""Sprite types (enemies and scenery): import images, pack .SPR files the
game loads per level (docs/sprites.md).

Usage:
    python3 tools/sprites.py import NAME IMAGE.png [options]
        makes sprite type NAME from any image: every depth size, colours
        matched to the game palette. Writes sprites/NAME/*.png (one PNG per
        frame, at game size: touch them up by hand if you like),
        sprites/NAME/preview.png and sprites/NAME.json.
          --width PX        depth-0 width in pixels (default 64)
          --height ROWS     depth-0 height in rows (default: from the image,
                            corrected for the IIgs's taller pixels)
          --kind K          enemy (default) or scenery (static obstacles: no
                            animation, 16 depths, default flags solid,shoot)
          --depths N        depth sizes (default 15, scenery 16; farther
                            uses the smallest; scenery appears at the last)
          --anim A.png ...  more poses (the main image is the first); spread
                            over the engine's 4 animation frames
          --anim-depths N   animate at the N nearest depths (4 poses at each
                            size), still beyond; "auto" (default) = as many
                            as fit the slot; 0 = the old way: full-size poses
                            at depth 0 (or while a path holds it open) only
          --anim-speed N    animation rate (default 2)
          --key RRGGBB      background colour (default: the image's alpha,
                            else its top-left pixel)
          --colours 1,2,..  palette slots to use (default all sprite-safe)
          --flags a,b       solid, shoot, tall, fly, indestructible
                            (default solid,shoot,fly; scenery solid,shoot)
          --file NAME.SPR   disk file name (default from NAME)
          --force           replace an existing type
    python3 tools/sprites.py build [--src <asset dir>] [--out build/SPR]
        packs every sprites/*.json into <out>/<FILE>.SPR (types made from
        FTA .SHP files need --src, the folder build.sh takes them from)
    python3 tools/sprites.py preview NAME
        redraws sprites/NAME/preview.png from its frame PNGs
    python3 tools/sprites.py info <file.SPR>
        prints a packed file's header and frame table

A type file names its pixel source, "source_frames" (a folder of frame PNGs
under sprites/) or "source_shp" (an FTA .SHP file), and lists its frames:
"anim_frames" (0 or 4) and "anim_depths": with anim_depths n > 0, the 4
poses at each of the n nearest depths (frame depth*4 + pose), then one still
frame per farther depth; with anim_depths 0, the 4 animation frames (shown
at depth 0 or while open), then one frame per depth, largest first.

.SPR layout (little-endian):
    0  'SP'           magic
    2  version (1)
    3  frame count    (1..SPR_MAX_FRAMES)
    4  depths         (depth sizes; depths past the last use the smallest)
    5  anim frames    (frames 0..n-1 animate at depth 0; 0 = none;
                       $80 + n: 4 poses at each of the n nearest depths)
    6  anim speed     (frame clock right-shift: 1 = every 2 frames, ...)
    7  flags          (OF_* bits: 1 solid, 2 shootable, 4 tall, $10 flying,
                       $20 indestructible: shots glance off it, it never breaks)
    8  data offset    (word: where the pixel data starts)
   10  reserved word
   12  frame table    (frame count x 3 words: offset into the data, rows,
                       bytes per row)
       pixel data     (FTA shape bytes: 2 pixels per byte, high nibble on
                       the left, colour E = clear)
"""
import json
import math
import os
import struct
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SPRITE_DIR = os.path.join(ROOT, "sprites")
SPR_MAGIC = b"SP"
SPR_VERSION = 1
SPR_MAX_FRAMES = 32          # each enemy slot owns 32 shape numbers
SCENERY_MAX_FRAMES = 16      # each scenery slot 16
SPR_MAX_BYTES = 16384        # each slot's load buffer
SLOT_CODE = 32768            # each slot's built (compiled) code
CODE_PER_BYTE = 2.7          # built code per pixel byte (measured: about 2.6)
ANIM_FRAMES = 4              # Print_Shape's ping-pong plays frames 0-3
FLAGS = {"solid": 0x01, "shoot": 0x02, "tall": 0x04, "fly": 0x10, "indestructible": 0x20}
KINDS = ("enemy", "scenery")    # which slots a type loads into (levels: "enemies"/"scenery")
CLEAR = 0xE                  # transparent colour index
ASPECT = 1.2                 # SHR pixels are ~1.2x taller than wide
DECALAGE = [56, 44, 34, 28, 22, 18, 15, 12, 10, 8, 6, 5, 4, 3, 2, 1]

# The game's colours (palette 0, $0RGB) that sprites can use. 0 is
# repainted in the sky rows, 4 is the checkerboard, E is transparent.
GAME_RGB12 = {0x1: 0x000, 0x2: 0x466, 0x3: 0x449, 0x5: 0x092, 0x6: 0x640,
              0x7: 0x699, 0x8: 0xD94, 0x9: 0xFD4, 0xA: 0xD40, 0xB: 0x69D,
              0xC: 0x0D4, 0xD: 0x062, 0xF: 0xFFF}
PALETTE = {i: ((c >> 8) * 17, ((c >> 4) & 15) * 17, (c & 15) * 17)
           for i, c in GAME_RGB12.items()}
# what else on screen uses a colour (a level or boss palette change to it
# changes those too)
SHARED = {0x5: "bushes, the Harrier's shadow, dragon damage colours",
          0x8: "Harrier, explosions, shots", 0x9: "Harrier, explosions, shots",
          0xA: "Harrier, explosions, shots", 0xF: "Harrier, explosions, shots",
          0xC: "trees, bushes, dragon", 0xD: "trees, bushes, dragon"}
SKY, GROUND = (200, 168, 240), (164, 216, 164)   # preview backgrounds


class SpriteError(Exception):
    pass


def registry():
    """name -> type dict, for every sprites/*.json."""
    out = {}
    for fn in sorted(os.listdir(SPRITE_DIR)):
        if fn.endswith(".json"):
            t = json.load(open(os.path.join(SPRITE_DIR, fn)))
            out[t["name"]] = t
    return out


def frame_count(t):
    """Frames a type needs: per-depth animation (anim_depths n) has 4 poses
    at each of the n nearest depths, then one per farther depth."""
    n = t.get("anim_depths", 0)
    return ANIM_FRAMES * n + t["depths"] - n if n else t["anim_frames"] + t["depths"]


def still_frame(t, depth):
    """Frame index the engine draws at this depth when not animating (and
    pose 0 at an animated depth: every pose of a depth has the same size)."""
    d = min(depth, t["depths"] - 1)
    n = t.get("anim_depths", 0)
    if n:
        return ANIM_FRAMES * d if d < n else 3 * n + d
    return t["anim_frames"] + d


def anim_byte(t):
    n = t.get("anim_depths", 0)
    return 0x80 | n if n else t["anim_frames"]


def check_type(t):
    name = t.get("name", "?")
    frames = t.get("frames", [])
    limit = SCENERY_MAX_FRAMES if t.get("kind") == "scenery" else SPR_MAX_FRAMES
    if not 1 <= len(frames) <= limit:
        raise SpriteError(f"{name}: 1-{limit} frames, has {len(frames)}")
    n = t.get("anim_depths", 0)
    if n and (t["anim_frames"] != ANIM_FRAMES or not 1 <= n <= t["depths"]):
        raise SpriteError(f"{name}: anim_depths needs anim_frames 4 and 1..depths")
    if frame_count(t) != len(frames):
        raise SpriteError(f"{name}: frame count must be " + (
            "4 x anim_depths + the still depths" if n else "anim_frames + depths"))
    if t["anim_frames"] not in (0, ANIM_FRAMES):
        raise SpriteError(f"{name}: anim_frames must be 0 or {ANIM_FRAMES} "
                          "(the engine's animation plays 4 frames)")
    if not t["depths"] >= 1:
        raise SpriteError(f"{name}: needs at least one depth size")
    if t.get("kind", "enemy") not in KINDS:
        raise SpriteError(f"{name}: kind must be one of {', '.join(KINDS)}")
    if t.get("kind") == "scenery" and t["anim_frames"]:
        raise SpriteError(f"{name}: scenery doesn't animate (anim_frames must be 0)")
    f = t["file"]
    if not (f.endswith(".SPR") and 5 <= len(f) <= 12 and f[:-4].isalnum() and f[:-4].isupper()):
        raise SpriteError(f"{name}: file must be up to 8 capital letters/digits + .SPR")
    for k in t["flags"]:
        if k not in FLAGS:
            raise SpriteError(f"{name}: unknown flag {k} (known: {', '.join(FLAGS)})")


def pack(t, data):
    """Type dict (frames with offsets) + pixel bytes -> .SPR bytes."""
    check_type(t)
    frames = t["frames"]
    for i, fr in enumerate(frames):
        end = fr["offset"] + fr["rows"] * fr["bytes"]
        if end > len(data):
            raise SpriteError(f"{t['name']}: frame {i} runs past the pixel data")
    flags = sum(FLAGS[k] for k in t["flags"])
    data_off = 12 + 6 * len(frames)
    head = SPR_MAGIC + struct.pack("<BBBBBBHH", SPR_VERSION, len(frames), t["depths"],
                                   anim_byte(t), t["anim_speed"], flags, data_off, 0)
    table = b"".join(struct.pack("<HHH", f["offset"], f["rows"], f["bytes"]) for f in frames)
    out = head + table + bytes(data)
    if len(out) > SPR_MAX_BYTES:
        raise SpriteError(f"{t['name']}: {len(out)} bytes, the slot buffer holds {SPR_MAX_BYTES}")
    return out


def unpack(b):
    if b[:2] != SPR_MAGIC:
        raise SpriteError("not a .SPR file")
    ver, n, depths, anim, speed, flags, data_off, _ = struct.unpack_from("<BBBBBBHH", b, 2)
    frames = [dict(zip(("offset", "rows", "bytes"), struct.unpack_from("<HHH", b, 12 + 6 * i)))
              for i in range(n)]
    pd = anim & 0x7F if anim & 0x80 else 0
    return {"version": ver, "depths": depths, "anim_frames": ANIM_FRAMES if pd else anim,
            "anim_depths": pd, "anim_speed": speed,
            "flags": flags, "frames": frames, "data": b[data_off:]}


# ---------------------------------------------------------------- images

def _img():
    try:
        from PIL import Image
    except ImportError:
        raise SpriteError("needs Pillow: pip3 install pillow")
    return Image


def nearest(rgb, allowed):
    """Closest allowed palette index ("redmean" weighted RGB distance)."""
    r, g, b = rgb[:3]
    best, bd = None, None
    for i in allowed:
        pr, pg, pb = PALETTE[i]
        rm = (r + pr) / 2
        d = (2 + rm / 256) * (r - pr) ** 2 + 4 * (g - pg) ** 2 + (2 + (255 - rm) / 256) * (b - pb) ** 2
        if bd is None or d < bd:
            best, bd = i, d
    return best


def _clear_border_lines(im, px):
    """Screenshot crops often keep a 1-2 px line of window border along an
    edge: an outer row or column of one colour that isn't the background
    (the opposite corner's colour). Make such lines transparent."""
    def solid(cells):
        c = {px[x, y] for x, y in cells}
        return c.pop() if len(c) == 1 else None
    for _ in range(2):
        edges = {"l": [(0, y) for y in range(im.height)],
                 "r": [(im.width - 1, y) for y in range(im.height)],
                 "t": [(x, 0) for x in range(im.width)],
                 "b": [(x, im.height - 1) for x in range(im.width)]}
        bg = {px[0, 0], px[im.width - 1, im.height - 1], px[0, im.height - 1],
              px[im.width - 1, 0]}
        for side, cells in edges.items():
            c = solid(cells)
            if c and c[3] == 255:
                # the background is whatever the other corners mostly are
                inner = {"l": (1, 0), "r": (im.width - 2, 0), "t": (0, 1),
                         "b": (0, im.height - 2)}[side]
                if px[inner] != c:
                    for x, y in cells:
                        px[x, y] = (0, 0, 0, 0)


def load_source(path, key=None, crop=True):
    """An image as RGBA, background made transparent, cropped to the art
    (crop=False: uncropped, and the art's box)."""
    Image = _img()
    im = Image.open(path).convert("RGBA")
    px = im.load()
    opaque = all(px[x, y][3] == 255 for x in range(0, im.width, max(1, im.width // 16))
                 for y in range(0, im.height, max(1, im.height // 16)))
    if key is not None or opaque:
        k = tuple(int(key[i:i + 2], 16) for i in (0, 2, 4)) if key else px[0, 0][:3]
        _clear_border_lines(im, px)
        for y in range(im.height):
            for x in range(im.width):
                if sum(abs(a - b) for a, b in zip(px[x, y][:3], k)) <= 24:
                    px[x, y] = (0, 0, 0, 0)
    box = im.getbbox()
    if not box:
        raise SpriteError(f"{path}: nothing left after removing the background")
    return im.crop(box) if crop else (im, box)


def depth_sizes(w0, h0, depths):
    """(width px, rows) per depth: scaled like the engine's perspective
    (Decalage_Y), so a sprite keeps its world size at every depth. Widths
    are even (2 pixels per byte)."""
    out = []
    for d in range(depths):
        s = DECALAGE[d] / DECALAGE[0]
        w = max(4, int(round(w0 * s / 2)) * 2)
        h = max(2, int(round(h0 * s)))
        out.append((w, h))
    return out


def render(src, w, h, allowed):
    """Source RGBA -> (w x h) frame: a list of rows of colour indices."""
    Image = _img()
    small = src.resize((w, h), Image.BOX)     # area average (alpha-aware)
    px = small.load()
    return [[CLEAR if px[x, y][3] < 128 else nearest(px[x, y], allowed) for x in range(w)]
            for y in range(h)]


def frame_png(rows, path):
    Image = _img()
    h, w = len(rows), len(rows[0])
    im = Image.new("RGBA", (w, h))
    im.putdata([(0, 0, 0, 0) if c == CLEAR else PALETTE[c] + (255,) for r in rows for c in r])
    im.save(path)


def read_frame_png(path):
    """A frame PNG -> rows of colour indices (transparent pixels -> E,
    other colours -> nearest sprite-safe palette colour)."""
    Image = _img()
    im = Image.open(path).convert("RGBA")
    if im.width % 2:
        raise SpriteError(f"{path}: width must be even (2 pixels per byte)")
    px = im.load()
    cache = {}
    rows = []
    for y in range(im.height):
        row = []
        for x in range(im.width):
            p = px[x, y]
            if p[3] < 128 or p[:3] == (255, 0, 255):
                row.append(CLEAR)
            else:
                if p[:3] not in cache:
                    cache[p[:3]] = nearest(p, PALETTE)
                row.append(cache[p[:3]])
        rows.append(row)
    return rows


def rows_to_bytes(rows):
    return bytes((r[x] << 4) | r[x + 1] for r in rows for x in range(0, len(r), 2))


def frames_dir(t):
    return os.path.join(SPRITE_DIR, t["source_frames"])


def frame_paths(t):
    d = frames_dir(t)
    return [os.path.join(d, f"{i:02d}.png") for i in range(len(t["frames"]))]


def pixels_from_frames(t):
    """Pack a frames-folder type: returns (type with offsets, pixel bytes)."""
    data = bytearray()
    frames = []
    for i, p in enumerate(frame_paths(t)):
        if not os.path.exists(p):
            raise SpriteError(f"{t['name']}: missing frame {p}")
        rows = read_frame_png(p)
        b = rows_to_bytes(rows)
        frames.append({"offset": len(data), "rows": len(rows), "bytes": len(rows[0]) // 2})
        data += b
    return dict(t, frames=frames), bytes(data)


def preview(t, out=None):
    """Contact sheet: every frame at 3x on sky and on ground, labelled."""
    from PIL import Image, ImageDraw
    frames = [read_frame_png(p) for p in frame_paths(t)]
    z, pad = 3, 6
    cw = [len(f[0]) * z for f in frames]
    W = sum(cw) + pad * (len(frames) + 1)
    H0 = max(len(f) for f in frames) * z
    sheet = Image.new("RGB", (W, H0 * 2 + pad * 3 + 14), (40, 40, 40))
    d = ImageDraw.Draw(sheet)
    x = pad
    for i, f in enumerate(frames):
        for band, bg in enumerate((SKY, GROUND)):
            y0 = pad + band * (H0 + pad)
            d.rectangle([x, y0, x + cw[i] - 1, y0 + H0 - 1], fill=bg)
            for ry, row in enumerate(f):
                for rx, c in enumerate(row):
                    if c != CLEAR:
                        yy = y0 + H0 - len(f) * z + ry * z
                        d.rectangle([x + rx * z, yy, x + rx * z + z - 1, yy + z - 1],
                                    fill=PALETTE[c])
        a, n = t["anim_frames"], t.get("anim_depths", 0)
        if n:
            label = f"d{i // 4}.{i % 4}" if i < 4 * n else f"d{i - 3 * n}"
        else:
            label = f"a{i}" if i < a else f"d{i - a}"
        d.text((x, H0 * 2 + pad * 2 + 2), label, fill=(230, 230, 230))
        x += cw[i] + pad
    path = out or os.path.join(frames_dir(t), "preview.png")
    sheet.save(path)
    return path


def anim_sources(image, anim, key, size0):
    """The main image and the animation poses, cropped to one box (the box
    around all of them on a shared canvas, else each centred in the largest)
    and that box's size at depth 0, scaled like the main image."""
    full = [load_source(a, key, crop=False) for a in [image] + list(anim)]
    if len({im.size for im, _ in full}) == 1:
        # same canvas: crop every pose by the box around all of them, so
        # a smaller pose stays smaller and in place (not stretched)
        boxes = [b for _, b in full]
        u = (min(b[0] for b in boxes), min(b[1] for b in boxes),
             max(b[2] for b in boxes), max(b[3] for b in boxes))
        mb = boxes[0]
        sx, sy = size0[0] / (mb[2] - mb[0]), size0[1] / (mb[3] - mb[1])
        W, H = u[2] - u[0], u[3] - u[1]
        srcs = [im.crop(u) for im, _ in full]
    else:
        # different canvases: crop each pose to its art, scale all of them
        # like the main image (no stretching) and centre them in one box
        print("note: animation images differ in canvas size: each pose is cropped "
              "to its art and centred (draw them on one canvas to control placement)")
        Image = _img()
        crops = [im.crop(b) for im, b in full]
        W, H = max(c.width for c in crops), max(c.height for c in crops)
        srcs = []
        for c in crops:
            pad = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            pad.paste(c, ((W - c.width) // 2, (H - c.height) // 2))
            srcs.append(pad)
        sx, sy = size0[0] / crops[0].width, size0[1] / crops[0].height
    aw = max(4, int(round(W * sx / 2)) * 2)
    ah = max(2, int(round(H * sy)))
    return srcs, aw, ah


def code_of(poses, still, pd):
    """code_estimate for 4 poses at the pd nearest depths + still beyond."""
    fr = [f for d in range(pd) for f in poses[d]] + still[pd:]
    return round(CODE_PER_BYTE * sum(len(f) * len(f[0]) // 2 for f in fr))


def plan_import(name, image, width=64, height=None, depths=None, anim=(), anim_speed=2,
                key=None, colours=None, flags=None, file=None, kind="enemy",
                anim_depths="auto"):
    """Everything import_image makes, without writing anything: returns
    (type dict, frames as rows of colour indices, packed .SPR bytes).
    anim_depths: with animation images, how many of the nearest depths get
    all 4 poses ("auto": as many as fit the slot; 0: full-size poses shown
    at depth 0 or while open, the trident's way)."""
    if not name.isidentifier() or name != name.lower():
        raise SpriteError("name: lowercase letters, digits and _")
    if kind not in KINDS:
        raise SpriteError(f"kind: one of {', '.join(KINDS)}")
    if kind == "scenery" and anim:
        raise SpriteError("scenery doesn't animate (no --anim)")
    if depths is None:      # scenery appears at the horizon: all 16 depths
        depths = 16 if kind == "scenery" else 15
    if flags is None:
        flags = ("solid", "shoot") if kind == "scenery" else ("solid", "shoot", "fly")
    allowed = sorted(colours) if colours else sorted(PALETTE)
    for c in allowed:
        if c not in PALETTE:
            raise SpriteError(f"colour {c:X} is not sprite-safe (use {', '.join(f'{i:X}' for i in PALETTE)})")
    if width < 4 or width > 160:
        raise SpriteError("width: 4-160 pixels")
    src = load_source(image, key)
    if height is None:
        height = max(2, round(width * src.height / src.width / ASPECT))
    sizes = depth_sizes(width, height, depths)
    n_anim = ANIM_FRAMES if anim else 0
    frames, pd = [], 0
    if anim:
        srcs, aw, ah = anim_sources(image, anim, key, sizes[0])
        # spread the images over the engine's 4 ping-pong frames
        pick = [srcs[round(i * (len(srcs) - 1) / (ANIM_FRAMES - 1))] for i in range(ANIM_FRAMES)]
        if anim_depths == 0:                     # full-size poses at depth 0 only
            if n_anim + depths > SPR_MAX_FRAMES:
                depths = SPR_MAX_FRAMES - n_anim
                sizes = sizes[:depths]
                print(f"note: {depths} depth sizes ({SPR_MAX_FRAMES} frames per type)")
            frames += [render(s, aw, ah, allowed) for s in pick]
            frames += [render(src, w, h, allowed) for w, h in sizes]
        else:
            # every frame from the poses' common box, so sizes match
            psizes = depth_sizes(aw, ah, depths)
            poses = [[render(s, w, h, allowed) for s in pick] for w, h in psizes]
            still = [render(pick[0], w, h, allowed) for w, h in psizes]
            # most depths: 4n + (depths - n) <= 32 frames, then the slot's code
            most = min(depths, (SPR_MAX_FRAMES - depths) // (ANIM_FRAMES - 1))
            if anim_depths == "auto":
                pd = most
                while pd > 1 and code_of(poses, still, pd) > SLOT_CODE * 0.9:
                    pd -= 1
            else:
                pd = int(anim_depths)
                if not 1 <= pd <= most:
                    raise SpriteError(f"anim depths: 1-{most} with {depths} depths "
                                      f"({SPR_MAX_FRAMES} frames per type)")
            for d in range(pd):
                frames += poses[d]
            frames += still[pd:]
    else:
        frames += [render(src, w, h, allowed) for w, h in sizes]
    t = {"name": name, "kind": kind, "file": file or (name.upper()[:8] + ".SPR"),
         "source_frames": name,
         "source_image": os.path.relpath(os.path.abspath(image), ROOT),
         "depths": depths, "anim_frames": n_anim, "anim_depths": pd,
         "anim_speed": anim_speed if n_anim else 0,
         "flags": list(flags),
         "frames": [{"rows": len(f), "bytes": len(f[0]) // 2} for f in frames]}
    check_type(t)
    data = b"".join(rows_to_bytes(f) for f in frames)
    offs, o = [], 0
    for f in frames:
        offs.append(o)
        o += len(f) * len(f[0]) // 2
    tp = dict(t, frames=[dict(fr, offset=off) for fr, off in zip(t["frames"], offs)])
    return t, frames, pack(tp, data)


def import_image(name, image, force=False, **opts):
    """Make sprite type `name` from an image (see the module doc)."""
    tpath = os.path.join(SPRITE_DIR, name + ".json")
    if os.path.exists(tpath) and not force:
        raise SpriteError(f"{tpath} exists (use --force to replace it)")
    t, frames, spr = plan_import(name, image, **opts)
    fdir = os.path.join(SPRITE_DIR, name)
    os.makedirs(fdir, exist_ok=True)
    for old in os.listdir(fdir):
        if old.endswith(".png") and old[:2].isdigit():
            os.remove(os.path.join(fdir, old))
    for i, f in enumerate(frames):
        frame_png(f, os.path.join(fdir, f"{i:02d}.png"))
    json.dump(t, open(tpath, "w"), indent=1)
    open(tpath, "a").write("\n")
    pv = preview(t)
    report(t, frames, spr)
    print(f"wrote {tpath}, {fdir}/00-{len(frames) - 1:02d}.png, {pv}")
    return t


def report(t, frames, spr):
    for line in report_lines(t, frames, spr):
        print(line)


def report_lines(t, frames, spr):
    out = []
    used = {}
    for f in frames:
        for r in f:
            for c in r:
                if c != CLEAR:
                    used[c] = used.get(c, 0) + 1
    code = code_estimate(spr, frames)
    n = t.get("anim_depths", 0)
    kind = (f"4 poses at the {n} nearest depths" if n else f"{t['anim_frames']} animation")
    d0 = frames[still_frame(t, 0)]
    out.append(f"{t['name']}: {len(frames)} frames ({kind}, "
               f"{t['depths']} depths), depth 0 {len(d0[0])}x"
               f"{len(d0)} px; {len(spr)} bytes packed "
               f"(slot buffer {SPR_MAX_BYTES}); built code about {code} bytes (slot {SLOT_CODE})")
    if code > SLOT_CODE:
        out.append("WARNING: probably too big for a slot: try a smaller --width or fewer depths")
    total = sum(used.values())
    for c in sorted(used, key=lambda c: -used[c]):
        note = f"  (also {SHARED[c]})" if c in SHARED else ""
        out.append(f"  colour {c:X} #{GAME_RGB12[c]:03X}: {100 * used[c] / total:4.1f}%{note}")
    return out


def code_estimate(spr, frames):
    return round(CODE_PER_BYTE * (len(spr) - 12 - 6 * len(frames)))


def build(src, out):
    os.makedirs(out, exist_ok=True)
    for name, t in registry().items():
        if "source_frames" in t:
            tp, data = pixels_from_frames(t)
        else:
            if not src:
                raise SpriteError(f"{name}: made from {t['source_shp']}: needs --src")
            shp = open(os.path.join(src, t["source_shp"]), "rb").read()
            tp, data = t, shp[4:]     # FTA .SHP: 4-byte header, then pixels
        spr = pack(tp, data)
        path = os.path.join(out, t["file"])
        open(path, "wb").write(spr)
        print(f"{name}: {path} ({len(spr)} bytes, {len(t['frames'])} frames)")


def opt(args, flag, default=None, n=1):
    if flag not in args:
        return default
    i = args.index(flag)
    if n == "*":
        vals = []
        for a in args[i + 1:]:
            if a.startswith("--"):
                break
            vals.append(a)
        return vals
    return args[i + 1]


def main():
    args = sys.argv[1:]
    try:
        if args[:1] == ["import"] and len(args) >= 3:
            cols = opt(args, "--colours")
            import_image(
                args[1], args[2], width=int(opt(args, "--width", 64)),
                height=int(opt(args, "--height")) if "--height" in args else None,
                depths=int(opt(args, "--depths")) if "--depths" in args else None,
                anim=opt(args, "--anim", [], "*"),
                anim_speed=int(opt(args, "--anim-speed", 2)), key=opt(args, "--key"),
                anim_depths=(lambda v: v if v == "auto" else int(v))(opt(args, "--anim-depths", "auto")),
                colours=[int(c, 16) for c in cols.split(",")] if cols else None,
                flags=opt(args, "--flags").split(",") if "--flags" in args else None,
                file=opt(args, "--file"), force="--force" in args,
                kind=opt(args, "--kind", "enemy"))
        elif args[:1] == ["build"]:
            build(opt(args, "--src"), opt(args, "--out", os.path.join(ROOT, "build", "SPR")))
        elif args[:1] == ["preview"] and len(args) == 2:
            print(preview(registry()[args[1]]))
        elif args[:1] == ["info"] and len(args) == 2:
            s = unpack(open(args[1], "rb").read())
            print({k: v for k, v in s.items() if k not in ("frames", "data")})
            for i, f in enumerate(s["frames"]):
                print(f"  frame {i}: {f['bytes'] * 2}x{f['rows']} px at +{f['offset']}")
        else:
            print(__doc__)
            sys.exit(2)
    except SpriteError as e:
        sys.exit(f"sprites: {e}")


if __name__ == "__main__":
    main()
