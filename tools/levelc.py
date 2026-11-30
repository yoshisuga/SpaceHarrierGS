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

OP_END, OP_SPEED, OP_AMBIENT, OP_PLACE, OP_THEME, OP_LOOP, OP_WAVE, OP_FORMATION = range(8)

# Object types available to levels: name -> (nature code, depth sizes).
# Keep in sync with ShapeInfo / ObjFlags in App.Main.s.
TYPES = {
    "tree": (0, 16),
    "rock": (1, 8),
    "bush": (2, 14),
}

# Enemy types available to waves: name -> nature code
ENEMIES = {
    "ship": 0x83,       # 15 distance sizes
    "robot": 0x84,      # 15 distance sizes
    "trident": 0x85,    # 5 distance sizes (depth 0-4), animates at depth 0
}
MAX_WAVE = 8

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


PATH_INDEX = {}


def compile_path(name, p):
    """Sample a keyframe path at every frame -> (frames bytes, n, loop)."""
    keys = sorted(p.get("keys", []), key=lambda k: k["t"])
    if not keys or keys[0]["t"] != 0:
        raise LevelError(f"path {name}: keys must start at t=0")
    fire = set(p.get("fire", []))
    # "open": [[from, to], ...] frame ranges (inclusive) in which an animated
    # enemy plays its open animation at any depth (flag bit 1)
    opened = set()
    for rng in p.get("open", []):
        a, b = rng
        opened.update(range(a, b + 1))
    # "shield": [[from, to], ...] frames in which shots can't hurt it
    # (flag bit 2), or "closed": shielded on every frame that isn't open
    shield_spec = p.get("shield", [])
    shielded = set()
    if shield_spec != "closed":
        for rng in shield_spec:
            a, b = rng
            shielded.update(range(a, b + 1))
    # "repeat": N plays the keys N times back to back (fire/open frames too)
    reps = p.get("repeat", 1)
    if not 1 <= reps <= 16:
        raise LevelError(f"path {name}: repeat must be 1-16")
    if reps > 1:
        span = keys[-1]["t"] + 1
        keys = [dict(k, t=k["t"] + r * span) for r in range(reps) for k in keys]
        fire = {f + r * span for r in range(reps) for f in fire}
        opened = {f + r * span for r in range(reps) for f in opened}
        shielded = {f + r * span for r in range(reps) for f in shielded}
    last = keys[-1]["t"]
    if shield_spec == "closed":
        shielded = set(range(last + 1)) - opened
    for f in fire:
        if not 0 <= f <= last:
            raise LevelError(f"path {name}: fire frame {f} outside 0..{last}")
    out = bytearray()
    for t in range(last + 1):
        for a, b in zip(keys, keys[1:]):
            if a["t"] <= t <= b["t"]:
                u = 0 if b["t"] == a["t"] else (t - a["t"]) / (b["t"] - a["t"])
                lerp = lambda f, d=0: a.get(f, d) + (b.get(f, d) - a.get(f, d)) * u
                break
        else:
            lerp = lambda f, d=0: keys[0].get(f, d)
        x = round(lerp("x"))
        alt = round(lerp("alt"))
        z = round(lerp("depth") * 16)
        if not -128 <= x <= 127:
            raise LevelError(f"path {name} frame {t}: x {x} outside -128..127")
        if not 0 <= alt <= 255:
            raise LevelError(f"path {name} frame {t}: alt {alt} outside 0..255")
        z = min(max(z, 0), 255)
        out += struct.pack("<bBBB", x, alt, z,
                           (1 if t in fire else 0) | (2 if t in opened else 0)
                           | (4 if t in shielded else 0))
    loop = p.get("loop")
    if loop is not None and not 0 <= loop <= last:
        raise LevelError(f"path {name}: loop frame outside 0..{last}")
    return struct.pack("<HH", last + 1, 0xFFFF if loop is None else loop) + out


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
    if op == "wave":
        etype = ev.get("type")
        if etype not in ENEMIES:
            raise LevelError(f"{where}: unknown enemy type '{etype}' (known: {', '.join(ENEMIES)})")
        path = ev.get("path")
        if path not in PATH_INDEX:
            raise LevelError(f"{where}: unknown path '{path}'")
        count = ev.get("count", 1)
        if not 1 <= count <= MAX_WAVE:
            raise LevelError(f"{where}: count must be 1-{MAX_WAVE}")
        interval = u8(ev.get("interval", 8), f"{where}: interval")
        dx = ev.get("dx", 0)
        x = ev.get("x", 0)
        if not -128 <= dx <= 127 or not -32768 <= x <= 32767:
            raise LevelError(f"{where}: dx/x out of range")
        flags = (1 if ev.get("mirror") else 0) | (2 if ev.get("alternate") else 0)
        if "formation" in ev:
            # one record per member: x (word), alt offset, delay, mirror, pad
            form = ev["formation"]
            if not 1 <= len(form) <= MAX_WAVE:
                raise LevelError(f"{where}: formation needs 1-{MAX_WAVE} members")
            out = bytearray([ENEMIES[etype], PATH_INDEX[path], len(form), 0])
            for i, m in enumerate(form):
                mx = x + m.get("x", 0)
                malt = m.get("alt", 0)
                delay = m.get("delay", 0)
                mir = 1 if (flags & 1) or ((flags & 2) and i % 2) or m.get("mirror") else 0
                if not -32768 <= mx <= 32767 or not -128 <= malt <= 127:
                    raise LevelError(f"{where}: formation member {i} x/alt out of range")
                out += struct.pack("<hbBBB", mx, malt, u8(delay, f"{where}: delay"), mir, 0)
            return OP_FORMATION, bytes(out)
        return OP_WAVE, struct.pack("<BBBBbBh", ENEMIES[etype], PATH_INDEX[path],
                                    count, interval, dx, flags, x)
    raise LevelError(f"{where}: unknown op '{op}'")


def compile_level(src):
    theme = src.get("theme", 0xFF)
    if theme != 0xFF and not 0 <= theme < NUM_THEMES:
        raise LevelError(f"header: theme must be 0-{NUM_THEMES - 1}")
    speed = speed_val(src.get("speed", 16), "header")
    events = src.get("events", [])
    PATH_INDEX.clear()
    PATH_INDEX.update({name: i for i, name in enumerate(src.get("paths", {}))})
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
    # Paths: table (count + offsets) then path data, before the events
    blobs = [compile_path(name, p) for name, p in src.get("paths", {}).items()]
    ptab = bytearray()
    pdata = bytearray()
    if blobs:
        ptab_off = HEADER_SIZE
        first_path = ptab_off + 2 + 2 * len(blobs)
        ptab += struct.pack("<H", len(blobs))
        off = first_path
        for b in blobs:
            ptab += struct.pack("<H", off)
            pdata += b
            off += len(b)
    else:
        ptab_off = 0
    first_event = HEADER_SIZE + len(ptab) + len(pdata)
    header = MAGIC + struct.pack("<BBHHH4x", VERSION, theme, speed, first_event, ptab_off)
    data = header + ptab + pdata + body
    if len(data) > MAX_SIZE:
        raise LevelError(f"level is {len(data)} bytes, max {MAX_SIZE}")
    return bytes(data)


def dump(data):
    names = {OP_END: "END", OP_SPEED: "SPEED", OP_AMBIENT: "AMBIENT",
             OP_PLACE: "PLACE", OP_THEME: "THEME", OP_LOOP: "LOOP", OP_WAVE: "WAVE",
             OP_FORMATION: "FORMATION"}
    ver, theme, speed, first, ptab = struct.unpack_from("<BBHHH", data, 4)
    print(f"header: v{ver} theme={theme} speed={speed} first=${first:04X} "
          f"paths=${ptab:04X} size={len(data)}")
    if ptab:
        n = struct.unpack_from("<H", data, ptab)[0]
        for i in range(n):
            po = struct.unpack_from("<H", data, ptab + 2 + 2 * i)[0]
            frames, loop = struct.unpack_from("<HH", data, po)
            fires = [f for f in range(frames) if data[po + 4 + 4 * f + 3] & 1]
            print(f"  path {i} at ${po:04X}: {frames} frames, loop "
                  f"{'none' if loop == 0xFFFF else loop}, fire at {fires}")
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
