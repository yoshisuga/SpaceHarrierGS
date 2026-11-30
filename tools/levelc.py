#!/usr/bin/env python3
"""Level compiler: levels/*.json -> binary .LVL for the engine.

Usage: python3 tools/levelc.py levels/level1.json -o build/L1.LVL
       python3 tools/levelc.py levels/level1.json --dump   (print events, no output)

Format spec: docs/level-format.md
"""

import argparse
import json
import struct
import sys

MAGIC = b"SHLV"
VERSION = 1
HEADER_SIZE = 16
MAX_SIZE = 0x8000          # LEVEL_BASE $438000 .. $43FFFF

OP_END, OP_SPEED, OP_AMBIENT, OP_PLACE, OP_THEME, OP_LOOP = range(6)

# Object types available to levels: name -> (nature code, depth sizes).
# Keep in sync with ShapeInfo / ObjFlags in App.Main.s.
TYPES = {
    "tree": (0, 16),
    "rock": (1, 8),
    "bush": (2, 14),
}

NUM_THEMES = 5
SPEED_MIN, SPEED_MAX = 1, 48
MAX_MIX = 8


class LevelError(Exception):
    pass


def u8(v, what):
    if not 0 <= v <= 255:
        raise LevelError(f"{what} must be 0-255, got {v}")
    return v


def type_code(name, where):
    if name not in TYPES:
        raise LevelError(f"{where}: unknown type '{name}' (known: {', '.join(TYPES)})")
    return TYPES[name][0]


def speed_val(v, where):
    if not SPEED_MIN <= v <= SPEED_MAX:
        raise LevelError(f"{where}: speed must be {SPEED_MIN}-{SPEED_MAX}, got {v}")
    return v


def encode_event(ev, idx):
    where = f"event {idx} (dist {ev.get('dist')}, op {ev.get('op')})"
    op = ev.get("op")
    if op == "end":
        return OP_END, b""
    if op == "loop":
        return OP_LOOP, b""
    if op == "speed":
        return OP_SPEED, struct.pack("<H", speed_val(ev["speed"], where))
    if op == "theme":
        t = ev["theme"]
        if not 0 <= t < NUM_THEMES:
            raise LevelError(f"{where}: theme must be 0-{NUM_THEMES - 1}")
        return OP_THEME, bytes([t, 0])
    if op == "place":
        code = type_code(ev["type"], where)
        x = ev.get("x", 0)
        if not -32768 <= x <= 32767:
            raise LevelError(f"{where}: x out of range")
        flags = 1 if ev.get("indestructible") else 0
        alt = u8(ev.get("alt", 0), f"{where}: alt")
        return OP_PLACE, struct.pack("<BBhBB", code, flags, x, alt, 0)
    if op == "ambient":
        density = u8(ev.get("density", 16), f"{where}: density")
        spread = u8(ev.get("spread", 64), f"{where}: spread")
        mix = ev.get("mix", [])
        if density and not mix:
            raise LevelError(f"{where}: ambient with density > 0 needs a mix")
        if len(mix) > MAX_MIX:
            raise LevelError(f"{where}: at most {MAX_MIX} mix entries")
        total = sum(m.get("weight", 1) for m in mix)
        out = bytearray([density, spread, len(mix), 0])
        cum = 0
        for i, m in enumerate(mix):
            code = type_code(m["type"], where)
            w = m.get("weight", 1)
            if w <= 0:
                raise LevelError(f"{where}: weight must be > 0")
            cum += w
            cw = round(cum * 256 / total)
            if i == len(mix) - 1:
                cw = 0          # last entry: catch-all (means 256)
            amin, amax = m.get("alt", [0, 0])
            u8(amin, f"{where}: alt min"); u8(amax, f"{where}: alt max")
            if amax < amin:
                raise LevelError(f"{where}: alt max < alt min")
            out += bytes([code, min(cw, 255), amin, amax])
        return OP_AMBIENT, bytes(out)
    raise LevelError(f"{where}: unknown op '{op}'")


def compile_level(src):
    theme = src.get("theme", 0xFF)
    if theme != 0xFF and not 0 <= theme < NUM_THEMES:
        raise LevelError(f"header: theme must be 0-{NUM_THEMES - 1}")
    speed = speed_val(src.get("speed", 16), "header")
    events = src.get("events", [])
    # Stable sort keeps authoring order for events at the same distance
    order = sorted(range(len(events)), key=lambda i: events[i].get("dist", 0))
    body = bytearray()
    for i in order:
        ev = events[i]
        dist = ev.get("dist", 0)
        if not 0 <= dist <= 0xFFFF:
            raise LevelError(f"event {i}: dist must be 0-65535")
        op, params = encode_event(ev, i)
        length = 4 + len(params)
        body += struct.pack("<HBB", dist, op, length) + params
    if not events or events[order[-1]].get("op") not in ("end", "loop"):
        last = events[order[-1]].get("dist", 0) if events else 0
        body += struct.pack("<HBB", last, OP_END, 4)
    header = MAGIC + struct.pack("<BBHH6x", VERSION, theme, speed, HEADER_SIZE)
    data = header + body
    if len(data) > MAX_SIZE:
        raise LevelError(f"level is {len(data)} bytes, max {MAX_SIZE}")
    return bytes(data)


def dump(data):
    names = {OP_END: "END", OP_SPEED: "SPEED", OP_AMBIENT: "AMBIENT",
             OP_PLACE: "PLACE", OP_THEME: "THEME", OP_LOOP: "LOOP"}
    ver, theme, speed, first = struct.unpack_from("<BBHH", data, 4)
    print(f"header: v{ver} theme={theme} speed={speed} first=${first:04X} size={len(data)}")
    p = first
    while p < len(data):
        dist, op, ln = struct.unpack_from("<HBB", data, p)
        print(f"  ${p:04X} dist={dist:5d} {names.get(op, op):8s} len={ln:2d} "
              f"{data[p + 4:p + ln].hex(' ')}")
        p += ln


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source")
    ap.add_argument("-o", "--output")
    ap.add_argument("--dump", action="store_true", help="print compiled events")
    args = ap.parse_args()
    with open(args.source) as f:
        src = json.load(f)
    try:
        data = compile_level(src)
    except (LevelError, KeyError) as e:
        sys.exit(f"{args.source}: {e}")
    if args.dump or not args.output:
        dump(data)
    if args.output:
        with open(args.output, "wb") as f:
            f.write(data)
        print(f"{args.source} -> {args.output} ({len(data)} bytes)")


if __name__ == "__main__":
    main()
