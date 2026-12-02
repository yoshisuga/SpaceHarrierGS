#!/usr/bin/env python3
"""Enemy sprite sets: sprites/<name>.json -> .SPR files the game loads per
level (docs/sprites.md).

Usage:
    python3 tools/sprites.py build --src <asset dir> --out build/SPR
        packs every sprites/*.json into <out>/<FILE>.SPR
    python3 tools/sprites.py info <file.SPR>
        prints a packed file's header and frame table

A type file names its pixel source ("source_shp": a FTA .SHP file, relative
to --src) and describes its frames: one per depth (largest first), plus
"anim_frames" extra frames before them that animate at depth 0.

.SPR layout (little-endian):
    0  'SP'           magic
    2  version (1)
    3  frame count    (1..SPR_MAX_FRAMES)
    4  depths         (depth sizes; depths past the last use the smallest)
    5  anim frames    (frames 0..n-1 animate at depth 0; 0 = none)
    6  anim speed     (frame clock right-shift: 1 = every 2 frames, ...)
    7  flags          (OF_* bits: 1 solid, 2 shootable, 4 tall, $10 flying)
    8  data offset    (word: where the pixel data starts)
   10  reserved word
   12  frame table    (frame count x 3 words: offset into the data, rows,
                       bytes per row)
       pixel data     (FTA shape bytes: 2 pixels per byte, colour E = clear)
"""
import json
import os
import struct
import sys

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
SPRITE_DIR = os.path.join(ROOT, "sprites")
SPR_MAGIC = b"SP"
SPR_VERSION = 1
SPR_MAX_FRAMES = 16          # each enemy slot owns 16 shape numbers
SPR_MAX_BYTES = 16384        # each slot's load buffer
FLAGS = {"solid": 0x01, "shoot": 0x02, "tall": 0x04, "fly": 0x10}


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


def check_type(t):
    name = t.get("name", "?")
    frames = t.get("frames", [])
    if not 1 <= len(frames) <= SPR_MAX_FRAMES:
        raise SpriteError(f"{name}: 1-{SPR_MAX_FRAMES} frames, has {len(frames)}")
    if t["anim_frames"] + t["depths"] != len(frames):
        raise SpriteError(f"{name}: anim_frames + depths must equal the frame count")
    if not t["depths"] >= 1:
        raise SpriteError(f"{name}: needs at least one depth size")
    f = t["file"]
    if not (f.endswith(".SPR") and 5 <= len(f) <= 12 and f[:-4].isalnum() and f[:-4].isupper()):
        raise SpriteError(f"{name}: file must be up to 8 capital letters/digits + .SPR")
    for k in t["flags"]:
        if k not in FLAGS:
            raise SpriteError(f"{name}: unknown flag {k} (known: {', '.join(FLAGS)})")


def pack(t, data):
    """Type dict + pixel bytes -> .SPR bytes."""
    check_type(t)
    frames = t["frames"]
    for i, fr in enumerate(frames):
        end = fr["offset"] + fr["rows"] * fr["bytes"]
        if end > len(data):
            raise SpriteError(f"{t['name']}: frame {i} runs past the pixel data")
    flags = sum(FLAGS[k] for k in t["flags"])
    data_off = 12 + 6 * len(frames)
    head = SPR_MAGIC + struct.pack("<BBBBBBHH", SPR_VERSION, len(frames), t["depths"],
                                   t["anim_frames"], t["anim_speed"], flags, data_off, 0)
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
    return {"version": ver, "depths": depths, "anim_frames": anim, "anim_speed": speed,
            "flags": flags, "frames": frames, "data": b[data_off:]}


def build(src, out):
    os.makedirs(out, exist_ok=True)
    for name, t in registry().items():
        shp = open(os.path.join(src, t["source_shp"]), "rb").read()
        spr = pack(t, shp[4:])        # FTA .SHP: 4-byte header, then pixels
        path = os.path.join(out, t["file"])
        open(path, "wb").write(spr)
        print(f"{name}: {path} ({len(spr)} bytes, {len(t['frames'])} frames)")


def main():
    args = sys.argv[1:]
    try:
        if args[:1] == ["build"]:
            src = args[args.index("--src") + 1]
            out = args[args.index("--out") + 1] if "--out" in args else os.path.join(ROOT, "build", "SPR")
            build(src, out)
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
