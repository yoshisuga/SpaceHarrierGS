#!/usr/bin/env python3
"""Level compiler: levels/*.json -> binary .LVL for the engine.

Usage: python3 tools/levelc.py levels/level1.json -o build/L1.LVL
       python3 tools/levelc.py levels/level1.json --dump   (print events, no output)

Format spec: docs/level-format.md
"""

import argparse
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sprites  # noqa: E402  (enemy sprite registry: sprites/*.json)

MAGIC = b"SHLV"
VERSION = 1
HEADER_SIZE = 18
MAX_SIZE = 0x8000          # LEVEL_BASE $438000 .. $43FFFF

(OP_END, OP_SPEED, OP_AMBIENT, OP_PLACE, OP_THEME, OP_LOOP, OP_WAVE, OP_FORMATION,
 OP_BOSS, OP_WAIT_BOSS, OP_TEXT, OP_BACKDROP, OP_MUSIC) = range(13)

# Music (docs/music.md): "main" is MUSIC.NTP; any other name is
# music/<name>.ntp, copied by build.sh to /s/SONGS/<NAME>.NTP. The game
# preloads a level's songs at level start (up to MUSIC_MAX besides main).
MUSIC_MAX = 3


def music_params(ev, where, until_boss_dies=False):
    """slot (filled in by the game; 0 = main), flags (bit0: back to main
    when the boss dies), path length (word), GS/OS path, pad to even."""
    name = ev.get("name")
    if not isinstance(name, str) or not name.replace("_", "").isalnum() or len(name) > 8:
        raise LevelError(f"{where}: music name: up to 8 letters/digits ('main' = MUSIC.NTP)")
    flags = 1 if until_boss_dies else 0
    if name.lower() == "main":
        return bytes([0, flags]) + struct.pack("<H", 0)
    path = ("SONGS/" + name.upper() + ".NTP").encode()
    out = bytes([0xFF, flags]) + struct.pack("<H", len(path)) + path
    return out + (b"\0" if len(out) % 2 else b"")

# Backdrops (docs/backdrops.md): "mountains" is FTA's, always loaded
# (backdrop 0); a level loads up to 6 more from backdrops/<name>.png,
# packed by build.sh to /s/BACK/<NAME>.BD
BACKDROP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backdrops")
BACKDROP_MAX = 6
BACKDROPS = {}          # name -> index, set per level by compile_level


def backdrop_file(name):
    return name.upper()[:8] + ".BD"


def backdrop_names(src, events):
    """The level's own backdrops in order of first use (index 1..)."""
    names = []
    for e in events:
        n = e.get("name") if e.get("op") == "backdrop" else None
        if n is None or n == "mountains" or n in names:
            continue
        if not isinstance(n, str) or not n.replace("_", "").isalnum() or len(n) > 8:
            raise LevelError(f"backdrop '{n}': up to 8 letters/digits")
        if not os.path.exists(os.path.join(BACKDROP_DIR, n + ".png")):
            raise LevelError(f"backdrop '{n}': no backdrops/{n}.png")
        names.append(n)
    if len(names) > BACKDROP_MAX:
        raise LevelError(f"a level can use {BACKDROP_MAX} backdrops besides "
                         f"the mountains ({len(names)} here)")
    return names

# Text events (docs/text.md): the play area is 128 bytes (256 pixels) wide,
# a character is 4 bytes (8 pixels) wide and 8 rows high
TEXT_CHARS = 32
TEXT_ROWS = 200 - 8
# "font": "title" (TITLE.BIN, tools/font.py): 20 x 18 pixel cells, a letter
# every 9 bytes (18 pixels); the last cell is 10 bytes wide
TITLE_ADV, TITLE_CELL, TITLE_H = 9, 10, 18
TITLE_CHARS = (128 - TITLE_CELL) // TITLE_ADV + 1      # 14
# Shown at distance 0 unless the level sets "banner": false or has its own
# text at distance 0
DEFAULT_BANNER = [
    {"dist": 0, "op": "text", "text": "Welcome to the Fantasy Zone!", "row": 40,
     "frames": 90},
    {"dist": 0, "op": "text", "text": "Get ready!", "row": 52, "frames": 90},
]


def text_width(text, title):
    """Bytes a message covers on screen."""
    if title:
        return TITLE_ADV * (len(text) - 1) + TITLE_CELL if text else 0
    return 4 * len(text)


def text_params(ev, where):
    """TEXT event fields: row, byte column, colour, flags (bit 0 = title font),
    frames, text, 0 (even length)."""
    text = ev.get("text", "")
    if not isinstance(text, str):
        raise LevelError(f"{where}: text must be a string")
    font = ev.get("font", "small")
    if font not in ("small", "title"):
        raise LevelError(f"{where}: font must be \"small\" or \"title\"")
    title = font == "title"
    most = TITLE_CHARS if title else TEXT_CHARS
    if len(text) > most:
        raise LevelError(f"{where}: text is {len(text)} characters, max {most}"
                         + (" in the title font" if title else ""))
    for ch in text:
        if not (32 <= ord(ch) <= 95 or "a" <= ch <= "z"):
            raise LevelError(f"{where}: character {ch!r} isn't in the font "
                             "(space to '_', letters)")
    row = ev.get("row", 40)
    last = 200 - (TITLE_H if title else 8)
    if not isinstance(row, int) or not 0 <= row <= last:
        raise LevelError(f"{where}: row must be 0-{last}")
    width = text_width(text, title)
    x = ev.get("x", "center")
    if x in ("center", "centre"):
        col = (128 - width) // 2
    else:
        if not isinstance(x, int) or not 0 <= x <= 255:
            raise LevelError(f"{where}: x must be 0-255 (pixels) or \"center\"")
        col = x // 2
    if col + width > 128:
        raise LevelError(f"{where}: text runs past the right edge "
                         f"({len(text)} characters from x {col * 2})")
    colour = ev.get("colour", ev.get("color", 15))
    if not 0 <= colour <= 15:
        raise LevelError(f"{where}: colour must be 0-15")
    frames = ev.get("frames", 90)
    if not 0 <= frames <= 0xFFFE:
        raise LevelError(f"{where}: frames must be 0-65534 (0 = stays)")
    out = struct.pack("<BBBBH", row, col, colour, 1 if title else 0, frames) \
        + text.encode("ascii") + b"\0"
    if len(out) % 2:
        out += b"\0"
    return out

# Scenery sprite slots (docs/sprites.md): a level's "scenery" (up to 4
# types from sprites/*.json with "kind": "scenery") are loaded into the
# engine's scenery slots; slot i's objects have nature SSLOT_NATURES[i].
SSLOT_NATURES = [0x00, 0x01, 0x02, 0x8B]
DEFAULT_SCENERY = ["tree", "rock", "bush"]       # the engine's default set
# Scenery types available to this level's place/ambient: name -> nature
TYPES = {}

# Enemy sprite slots (docs/sprites.md): a level's "enemies" (up to 4
# types from sprites/*.json) are loaded into the engine's slots at level
# start; slot i's enemies have nature ESLOT_NATURES[i].
ESLOT_NATURES = [0x83, 0x84, 0x85, 0x8A]
DEFAULT_ENEMIES = ["ship", "robot", "trident"]   # the engine's DefaultSet
ESET_MAX = 64              # set table bytes (count + paths, zero padded)
# Enemy types available to this level's waves: name -> nature (per level)
ENEMIES = {}
MAX_WAVE = 8

# Bosses: name -> head nature. The body uses the dragon body natures.
BOSSES = {
    "dragon": 0x87,
}
MAX_BOSS_SEGMENTS = 7      # head + body share the 8 enemy slots

# Perspective and sprite sizes, for placing boss body segments on screen
DECALAGE = [56, 44, 34, 28, 22, 18, 15, 12, 10, 8, 6, 5, 4, 3, 2, 1]


def dec4(z):
    """Engine's DecZ4[z]: 4 x the perspective factor at z (1/16 depth),
    linear between whole depths; 4 x DECALAGE[d] at z = d*16. Enemies on
    paths and boss parts are projected with it (smooth between depths)."""
    d = min(z >> 4, 15)
    a = DECALAGE[d]
    b = DECALAGE[d + 1] if d < 15 else a
    return int(4 * (a + (b - a) * (z & 15) / 16) + 0.5)


def enemy_dec4(slot, depth, z):
    """Print_Shape's scale (x4) for an object: enemy slots (8-15) whose z
    agrees with their depth use z, everything else the whole depth."""
    if 8 <= slot < 16 and z >> 4 == depth:
        return dec4(z)
    return 4 * DECALAGE[depth]
HORIZON = 138
ASPECT = 1.2               # SHR pixels are ~1.2x taller than wide


def _frame_sizes(label, n, fallback):
    """Sprite (width px, height rows) per depth, from a Tbl_* table in App.Main.s."""
    import os
    import re
    try:
        src = open(os.path.join(os.path.dirname(__file__), "..", "App.Main.s")).read()
        block = src.split("\n" + label + "\n", 1)[1]
        rows = re.findall(r"^\s+da\s+([$\w]+),\s*([$\w]+),\s*([$\w]+)", block, re.M)[:n]
        conv = lambda v: int(v[1:], 16) if v.startswith("$") else int(v)
        return [(conv(c) * 2, conv(h)) for _, h, c in rows]
    except (OSError, IndexError):
        return fallback


HEAD_SZ = _frame_sizes("Tbl_Face", 16, [(64, 40)] * 16)
BODY_SZ = _frame_sizes("Tbl_Mid", 15, [(48, 24)] * 15)
BACK_SZ = _frame_sizes("Tbl_Back", 16, [(48, 24)] * 16)
HEAD_W, HEAD_H = [w for w, _ in HEAD_SZ], [h for _, h in HEAD_SZ]
BODY_W, BODY_H = [w for w, _ in BODY_SZ], [h for _, h in BODY_SZ]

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
        raise LevelError(f"{where}: scenery type '{name}' is not in this level's "
                         f"\"scenery\" ({', '.join(TYPES)})")
    return TYPES[name]


def speed_val(v, where):
    if not SPEED_MIN <= v <= SPEED_MAX:
        raise LevelError(f"{where}: speed must be {SPEED_MIN}-{SPEED_MAX}, got {v}")
    return v


PATH_INDEX = {}
PATHS = {}                 # name -> source path dict (for boss bodies)


FIELDS = ("x", "alt", "depth")
FIG8_POINTS = 32           # keys generated per figure-8 lap


def expand_figure8(name, k):
    """A {"t": T, "figure8": {...}} key -> the keys of a figure 8 lying flat
    on the ground (seen from above), one key every period/16 frames (use
    "smooth": true on the path for a curve through them).

    "lobes": "near_far" (default): one lobe close to the player, one far
    away, crossing at mid depth. x = width*sin(2a), depth from cos(a):
    starts at the far tip, sweeps right and in, crosses, swings left, comes
    straight at the player at the near tip, swings right, crosses back.
    "lobes": "left_right": the lobes sit either side, crossing in the
    middle; x = width*sin(a), depth from sin(2a); starts at the crossing.
    (Up close only about x -20..20 is on screen, so near_far is the one
    that comes at the player.)

    Altitude follows depth: alt_near at `near`, alt_far at `far` (or one
    "alt" for both). "laps" repeats it; "flip" mirrors it left/right.

    "near_width" (0..1, default 1) narrows the lobes towards the near tip:
    the side-to-side swing is scaled from 1 at `far` down to near_width at
    `near`. 0 makes the near tip a straight dive at the player that turns
    back at the centre instead of sweeping across the screen.

    "near_linger" (0.2..1, default 1, near_far only) shortens the time
    spent close up: depth = near + (far-near) * ((1+cos a)/2)^near_linger,
    so below 1 the near tip becomes a sharp turn instead of a slow arc.
    "dive_x" moves the near tip sideways (blended in towards the near tip,
    so the far tip stays at x 0 and laps still join up).

    Several figure8 keys in a row make varied laps: each starts at the far
    tip at x 0, so if they share "far" and "alt_far" they join up."""
    import math
    f = k["figure8"]
    t0, period = k["t"], f.get("period", 120)
    if not isinstance(period, int) or period < 8:
        raise LevelError(f"path {name}: figure8 period must be a whole number >= 8 frames")
    width, near, far = f.get("width", 25), f.get("near", 1), f.get("far", 8)
    alt_near, alt_far = f.get("alt_near", f.get("alt", 60)), f.get("alt_far", f.get("alt", 60))
    laps, flip = f.get("laps", 1), -1 if f.get("flip") else 1
    lobes = f.get("lobes", "near_far")
    near_width = f.get("near_width", 1)
    linger, dive_x = f.get("near_linger", 1), f.get("dive_x", 0)
    if not 0.2 <= linger <= 1:
        raise LevelError(f"path {name}: figure8 near_linger must be 0.2..1")
    if not 0 <= near_width <= 1:
        raise LevelError(f"path {name}: figure8 near_width must be 0..1")
    if lobes not in ("near_far", "left_right"):
        raise LevelError(f"path {name}: figure8 lobes must be near_far or left_right")
    if not 0 <= near < far <= 15:
        raise LevelError(f"path {name}: figure8 needs 0 <= near < far <= 15")
    mid, half = (near + far) / 2, (far - near) / 2
    keys = []
    for i in range(FIG8_POINTS * laps + 1):
        a = 2 * math.pi * i / FIG8_POINTS
        if lobes == "near_far":
            g = max(0.0, (1 + math.cos(a)) / 2) ** linger
            x, depth = width * math.sin(2 * a), near + (far - near) * g
        else:
            x, depth = width * math.sin(a), mid + half * math.sin(2 * a)
        u = (far - depth) / (far - near)          # 0 far .. 1 near
        x *= 1 - (1 - near_width) * u * u
        keys.append({"t": t0 + period * i / FIG8_POINTS, "x": flip * x + dive_x * u * u,
                     "alt": alt_far + (alt_near - alt_far) * u, "depth": depth})
    return keys


def path_keys(name, p):
    """A path's keys, sorted, with figure8 keys expanded and "repeat"
    unrolled (shared by compile_path and path_trail)."""
    keys = []
    for k in p.get("keys", []):
        keys += expand_figure8(name, k) if "figure8" in k else [k]
    keys.sort(key=lambda k: k["t"])
    # back-to-back figure 8s: the end of one is the start of the next
    dedup = []
    for k in keys:
        if dedup and abs(dedup[-1]["t"] - k["t"]) < 1e-9:
            if any(abs(dedup[-1].get(f, 0) - k.get(f, 0)) > 1e-6 for f in FIELDS):
                raise LevelError(f"path {name}: two different keys at t={k['t']}")
            continue
        dedup.append(k)
    keys = dedup
    if not keys or keys[0]["t"] != 0:
        raise LevelError(f"path {name}: keys must start at t=0")
    span = round(keys[-1]["t"]) + 1
    reps = p.get("repeat", 1)
    if reps > 1:
        keys = [dict(k, t=k["t"] + r * span) for r in range(reps) for k in keys]
    if keys[-1]["t"] != round(keys[-1]["t"]):
        raise LevelError(f"path {name}: the last key must be on a whole frame")
    return keys


def key_point(keys, t, smooth=False, loop=None):
    """(x, alt, depth) at time t. Straight lines between keys, or with
    "smooth" a curve through them (Catmull-Rom: each key's direction is
    taken from its neighbours; on a looping path whose last key matches
    the key at the loop frame, the curve wraps around the loop seamlessly)."""
    if t <= keys[0]["t"]:
        k = keys[0]
        return tuple(k.get(f, 0) for f in FIELDS)
    if t >= keys[-1]["t"]:
        k = keys[-1]
        return tuple(k.get(f, 0) for f in FIELDS)
    i = next(j for j in range(len(keys) - 1) if keys[j]["t"] <= t <= keys[j + 1]["t"])
    a, b = keys[i], keys[i + 1]
    dt = b["t"] - a["t"]
    u = 0 if dt == 0 else (t - a["t"]) / dt
    if not smooth or dt == 0:
        return tuple(a.get(f, 0) + (b.get(f, 0) - a.get(f, 0)) * u for f in FIELDS)
    # neighbours (wrapping on a closed loop)
    li = None
    if loop is not None:
        li = next((j for j, k in enumerate(keys) if k["t"] == loop), None)
        if li is not None and any(abs(keys[li].get(f, 0) - keys[-1].get(f, 0)) > 1e-6 for f in FIELDS):
            li = None
    def prev_of(j):
        if j > 0:
            return keys[j - 1], keys[j]["t"] - keys[j - 1]["t"]
        return None, 0
    def next_of(j):
        if j < len(keys) - 1:
            return keys[j + 1], keys[j + 1]["t"] - keys[j]["t"]
        return None, 0
    def tangent(j):
        pk, pdt = prev_of(j)
        nk, ndt = next_of(j)
        if li is not None and j == len(keys) - 1:
            nk, ndt = next_of(li)
        if li is not None and j == li:
            pk, pdt = prev_of(len(keys) - 1)
        out = []
        for f in FIELDS:
            v = keys[j].get(f, 0)
            if pk is not None and nk is not None:
                out.append((nk.get(f, 0) - pk.get(f, 0)) / (pdt + ndt))
            elif nk is not None:
                out.append((nk.get(f, 0) - v) / ndt)
            elif pk is not None:
                out.append((v - pk.get(f, 0)) / pdt)
            else:
                out.append(0)
        return out
    ma, mb = tangent(i), tangent(i + 1)
    h00, h10 = 2 * u**3 - 3 * u**2 + 1, u**3 - 2 * u**2 + u
    h01, h11 = -2 * u**3 + 3 * u**2, u**3 - u**2
    return tuple(h00 * a.get(f, 0) + h10 * dt * ma[n] + h01 * b.get(f, 0) + h11 * dt * mb[n]
                 for n, f in enumerate(FIELDS))


def compile_path(name, p):
    """Sample a keyframe path at every frame -> (frames bytes, n, loop)."""
    keys = path_keys(name, p)
    span = (round(keys[-1]["t"]) + 1) // p.get("repeat", 1)
    fire = set(p.get("fire", []))
    # "bursts": [{"t", "count", "every"}] = a flurry: count shots, one
    # every `every` frames from t (adds to "fire")
    for b in p.get("bursts", []):
        n, every = b.get("count", 4), b.get("every", 3)
        if not 1 <= n <= 8 or every < 1:
            raise LevelError(f"path {name}: a burst needs count 1-8 and every >= 1")
        fire.update(b["t"] + i * every for i in range(n))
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
        fire = {f + r * span for r in range(reps) for f in fire}
        opened = {f + r * span for r in range(reps) for f in opened}
        shielded = {f + r * span for r in range(reps) for f in shielded}
    last = round(keys[-1]["t"])
    loop = p.get("loop")
    if shield_spec == "closed":
        shielded = set(range(last + 1)) - opened
    for f in fire:
        if not 0 <= f <= last:
            raise LevelError(f"path {name}: fire frame {f} outside 0..{last}")
    out = bytearray()
    smooth = p.get("smooth", False)
    for t in range(last + 1):
        px, palt, pdepth = key_point(keys, t, smooth, loop)
        x = round(px)
        alt = round(palt)
        z = round(pdepth * 16)
        if not -128 <= x <= 127:
            raise LevelError(f"path {name} frame {t}: x {x} outside -128..127")
        if not 0 <= alt <= 255:
            raise LevelError(f"path {name} frame {t}: alt {alt} outside 0..255")
        z = min(max(z, 0), 255)
        out += struct.pack("<bBBB", x, alt, z,
                           (1 if t in fire else 0) | (2 if t in opened else 0)
                           | (4 if t in shielded else 0))
    if loop is not None and not 0 <= loop <= last:
        raise LevelError(f"path {name}: loop frame outside 0..{last}")
    return struct.pack("<HH", last + 1, 0xFFFF if loop is None else loop) + out


def path_trail(name, p):
    """The head's route as a function of continuous time t (frames).

    Same keys as compile_path. Before frame 0 a looping path wraps around
    its loop; a non-looping one extends backward along its first leg (so a
    boss arrives already stretched out)."""
    keys = path_keys(name, p)
    last = round(keys[-1]["t"])
    loop = p.get("loop")
    smooth = p.get("smooth", False)

    def at(t):
        if t < 0:
            if loop is not None:
                period = last + 1 - loop
                t = loop + (t - loop) % period
            elif len(keys) > 1 and keys[1]["t"] > 0:
                a, b = keys[0], keys[1]
                u = t / (b["t"] - a["t"])
                return tuple(a.get(f, 0) + (b.get(f, 0) - a.get(f, 0)) * u for f in FIELDS)
            else:
                t = 0
        return key_point(keys, t, smooth, loop)
    return at, last


def _interp(table, d):
    d = min(max(d, 0.0), len(table) - 1.0)
    i = int(d)
    if i >= len(table) - 1:
        return table[-1]
    return table[i] + (table[i + 1] - table[i]) * (d - i)


def quantize(pt):
    """What the engine stores: whole x and alt, z = depth*16 (0-255)."""
    x, alt, depth = pt
    return (max(-128, min(127, round(x))), max(0, min(255, round(alt))),
            max(0, min(255, round(depth * 16))))


def screen_pos(pt, height=0):
    """On-screen ground point (pixels, rows * ASPECT) of pt, projected
    exactly as Print_Shape does for an enemy: perspective from z (smooth
    between depths, dec4), whole x and alt, integer maths. `height` lifts
    it to a sprite's centre."""
    x, alt, z = quantize(pt)
    d4 = dec4(z)
    proj = min(abs(x), 255) * d4 >> 6
    px = (64 + (proj if x >= 0 else -proj)) * 2
    py = (HORIZON + (d4 >> 2) - ((alt * d4) >> 7) - height / 2) * ASPECT
    return px, py


def width_at(table, pt):
    """Sprite width (px) the engine draws at pt's whole-number depth."""
    d = min(quantize(pt)[2] >> 4, len(table) - 1)
    return table[d]


def sprite_box(pt, sizes):
    """Engine's on-screen box of a sprite at pt (pixels, rows * ASPECT):
    centred on x, standing on its ground point."""
    px, py = screen_pos(pt)
    d = min(quantize(pt)[2] >> 4, len(sizes) - 1)
    w, h = sizes[d]
    return px - w / 2, py - h * ASPECT, px + w / 2, py


def box_overlap(a, b):
    """How much two boxes overlap, as a fraction of the smaller one, in
    the worse of the two directions (negative = apart)."""
    # (each box gets BOX_SLACK px of margin: far away the sprites are a
    # few px tall and the whole-depth projection jumps by more than that)
    # ...but bigger sprites (closer) get less: there a few px is a gap
    sl = BOX_SLACK if min(a[3] - a[1], b[3] - b[1]) < 6 else 1
    ox = (min(a[2], b[2]) - max(a[0], b[0]) + 2 * sl) / (min(a[2] - a[0], b[2] - b[0]) + 2 * sl)
    oy = (min(a[3], b[3]) - max(a[1], b[1]) + 2 * sl) / (min(a[3] - a[1], b[3] - b[1]) + 2 * sl)
    return min(ox, oy)


MIN_BOX_OVERLAP = 0.3   # a segment must cover this much of its neighbour
HEAD_OVERLAP = 0.6      # ...more for the head: its drawn pixels are round,
                        # far from filling its box at the jaw
HIDDEN = 0.6            # a segment this much inside the box in front is hidden


def covered(box, front):
    """Fraction of box's area inside front."""
    w = min(box[2], front[2]) - max(box[0], front[0])
    h = min(box[3], front[3]) - max(box[1], front[1])
    if w <= 0 or h <= 0:
        return 0.0
    return w * h / ((box[2] - box[0]) * (box[3] - box[1]))
BOX_SLACK = 4


def compile_boss_body(name, p, segs, overlap):
    """Body table: for every head path frame, where each segment goes so
    the chain looks contiguous: each segment sits back along the head's
    route at an on-screen distance of overlap * (average sprite width)
    from the one in front of it."""
    at, last = path_trail(name, p)
    out = bytearray(struct.pack("<BH", segs, last + 1))
    for f in range(last + 1):
        prev = at(f)
        prev_w = width_at(HEAD_W, prev)
        prev_box = sprite_box(prev, HEAD_SZ)
        t = float(f)
        for k in range(segs):
            # measure between ground points (where each sprite stands): a
            # head is much taller than a body segment, so its centre sits
            # higher even at the same spot and would fake a distance
            # ...and stop early if the boxes would come apart (a head-on
            # dive barely moves the ground points on screen, but the
            # sprites shrink away from each other)
            ppx, ppy = screen_pos(prev)

            def seg(t):
                """Segment at time t: point, moving away?, its sprite sizes
                (Back sprites when moving away = depth grows with time;
                they're much narrower than the side-on Mid ones)."""
                cur = at(t)
                away = at(t + 0.25)[2] > cur[2]
                return cur, away, (BACK_SZ if away else BODY_SZ)
            while True:
                t -= 0.05
                cur, away, sizes = seg(t)
                cw = width_at([w for w, _ in sizes], cur)
                if box_overlap(prev_box, sprite_box(cur, sizes)) < (HEAD_OVERLAP if k == 0 else MIN_BOX_OVERLAP):
                    t += 0.05
                    cur, away, sizes = seg(t)
                    cw = width_at([w for w, _ in sizes], cur)
                    break
                cpx, cpy = screen_pos(cur)
                if (cpx - ppx) ** 2 + (cpy - ppy) ** 2 >= (overlap * (prev_w + cw) / 2) ** 2:
                    break
                if t < f - 400:
                    break
            x, alt, z = quantize(cur)
            out += struct.pack("<bBBB", x, alt, z, 1 if away else 0)
            prev, prev_w = cur, cw
            # a segment mostly hidden behind the sprite in front of it (a
            # big near head) can't link the chain on screen: then the next
            # one must reach that front sprite too
            box = sprite_box(cur, sizes)
            if covered(box, prev_box) < HIDDEN:
                prev_box = box
    return bytes(out)


BOSS_PAL_RESERVED = {0x0, 0x1, 0x4, 0xE}   # transparent/black, sidebar, checker


def parse_colour(c, where):
    """IIgs colour: "RGB" hex digits 0-F each (optionally with a leading #)."""
    c = str(c).lstrip("#")
    if len(c) != 3 or any(ch not in "0123456789abcdefABCDEF" for ch in c):
        raise LevelError(f"{where}: colour '{c}' must be 3 hex digits RGB, e.g. \"F80\"")
    return int(c, 16)


def compile_boss_palette(ev, idx):
    """Boss palette table: colour sets shown while the boss is alive (the
    game's 16 colours are shared, so the listed slots change everywhere on
    screen; the originals come back when the boss dies or leaves).
    count, every (frames per set), n, pad, n x slot*2 (words), then
    count x n colours (words)."""
    where = f"event {idx} (boss palette)"
    if "palette" in ev and "damage_palette" in ev:
        raise LevelError(f"{where}: use either palette or damage_palette")
    by_damage = "damage_palette" in ev
    sets = ev["damage_palette"] if by_damage else ev["palette"]
    if isinstance(sets, dict):
        sets = [sets]
    if not 1 <= len(sets) <= 16:
        raise LevelError(f"{where}: 1-16 colour sets")
    slots = sorted(int(k, 16) for k in sets[0])
    if not slots:
        raise LevelError(f"{where}: no colours")
    for s_ in slots:
        if s_ in BOSS_PAL_RESERVED or not 0 <= s_ <= 15:
            raise LevelError(f"{where}: colour slot {s_:X} can't change (0, 1, 4 and E are "
                             "transparent, sidebar and checkerboard)")
    for k, st in enumerate(sets):
        if sorted(int(c, 16) for c in st) != slots:
            raise LevelError(f"{where}: colour set {k} must list the same slots as set 0")
    every = 0 if by_damage else ev.get("palette_every", 8)
    if not by_damage and not 1 <= every <= 255:
        raise LevelError(f"{where}: palette_every must be 1-255 frames")
    out = bytearray(struct.pack("<BBBB", len(sets), every, len(slots), 0))
    out += b"".join(struct.pack("<H", s_ * 2) for s_ in slots)
    for st in sets:
        byslot = {int(k, 16): v for k, v in st.items()}
        out += b"".join(struct.pack("<H", parse_colour(byslot[s_], where)) for s_ in slots)
    if by_damage:
        # hits taken (0 .. health-1) -> colour set, the sets spread evenly
        # over the boss's health ("frames per set" 0 marks this mode)
        health = ev.get("health", 10)
        out += bytes(h * len(sets) // health for h in range(health))
        if len(out) % 2:
            out += b"\0"
    return bytes(out)


def encode_event(ev, idx):
    where = f"event {idx} (dist {ev.get('dist')}, op {ev.get('op')})"
    op = ev.get("op")
    if op == "end":
        return OP_END, b""
    if op == "loop":
        return OP_LOOP, b""
    if op == "wait_boss":       # hold the event list here while a boss is alive
        return OP_WAIT_BOSS, b""
    if op == "text":
        return OP_TEXT, text_params(ev, where)
    if op == "backdrop":
        name = ev.get("name")
        if name == "mountains":
            return OP_BACKDROP, bytes([0, 0])
        return OP_BACKDROP, bytes([BACKDROPS[name], 0])
    if op == "music":
        return OP_MUSIC, music_params(ev, where, ev.get("_boss_music", False))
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
            raise LevelError(f"{where}: enemy type '{etype}' is not in this level's "
                             f"\"enemies\" ({', '.join(ENEMIES)})")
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
        flags = ((1 if ev.get("mirror") else 0) | (2 if ev.get("alternate") else 0)
                 | (4 if ev.get("sight") else 0))     # bit 2: 'sight' sound per member
        if "formation" in ev:
            # one record per member: x (word), alt offset, delay, mirror, pad
            form = ev["formation"]
            if not 1 <= len(form) <= MAX_WAVE:
                raise LevelError(f"{where}: formation needs 1-{MAX_WAVE} members")
            out = bytearray([ENEMIES[etype], PATH_INDEX[path], len(form), flags & 4])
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
    if op == "boss":
        btype = ev.get("type")
        if btype not in BOSSES:
            raise LevelError(f"{where}: unknown boss type '{btype}' (known: {', '.join(BOSSES)})")
        if ev.get("path") not in PATH_INDEX:
            raise LevelError(f"{where}: unknown path '{ev.get('path')}'")
        segs = ev.get("segments", 5)
        if not 1 <= segs <= MAX_BOSS_SEGMENTS:
            raise LevelError(f"{where}: segments must be 1-{MAX_BOSS_SEGMENTS}")
        health = ev.get("health", 10)
        if not 1 <= health <= 255:
            raise LevelError(f"{where}: health must be 1-255")
        x = ev.get("x", 0)
        return OP_BOSS, struct.pack("<BBBBhHH", BOSSES[btype], PATH_INDEX[ev["path"]],
                                    segs, health, x, ev["_body_off"], ev.get("_pal_off", 0))
    raise LevelError(f"{where}: unknown op '{op}'")


def sprite_set(src, key="enemies"):
    """A level's sprite set: "enemies" or "scenery" -> (name -> nature,
    set table bytes or b""). Without the key the engine's default set is
    used (no table)."""
    kind = "enemy" if key == "enemies" else "scenery"
    natures = ESLOT_NATURES if key == "enemies" else SSLOT_NATURES
    default = DEFAULT_ENEMIES if key == "enemies" else DEFAULT_SCENERY
    names = src.get(key)
    explicit = names is not None
    names = default if names is None else names
    known = sprites.registry()
    if not isinstance(names, list) or not 1 <= len(names) <= len(natures):
        raise LevelError(f"{key}: a list of 1-{len(natures)} sprite types")
    if len(set(names)) != len(names):
        raise LevelError(f"{key}: each type once")
    for n in names:
        if n not in known:
            raise LevelError(f"{key}: unknown sprite type '{n}' "
                             f"(sprites/*.json: {', '.join(known)})")
        if known[n].get("kind", "enemy") != kind:
            raise LevelError(f"{key}: '{n}' is a {known[n].get('kind', 'enemy')} type, "
                             f"not {kind}")
    nat = {n: natures[i] for i, n in enumerate(names)}
    if not explicit:
        return nat, b""
    table = bytearray([len(names)])
    for n in names:
        path = ("SPR/" + known[n]["file"]).encode()
        table += struct.pack("<H", len(path)) + path
    if len(table) > ESET_MAX:
        raise LevelError(f"{key}: sprite file names too long for the set table")
    return nat, bytes(table) + bytes(ESET_MAX - len(table))


def scenery_types(src):
    """For checkers: the level's scenery (name -> nature, nature -> depth
    sizes), from its "scenery" set or the default one."""
    nat, _ = sprite_set(src, "scenery")
    reg = sprites.registry()
    return nat, {v: reg[k]["depths"] for k, v in nat.items()}


def enemy_set(src):
    return sprite_set(src, "enemies")


def compile_level(src):
    nat, eset = sprite_set(src, "enemies")
    ENEMIES.clear()
    ENEMIES.update(nat)
    snat, sset = sprite_set(src, "scenery")
    TYPES.clear()
    TYPES.update(snat)
    theme = src.get("theme", 0xFF)
    if theme != 0xFF and not 0 <= theme < NUM_THEMES:
        raise LevelError(f"header: theme must be 0-{NUM_THEMES - 1}")
    speed = speed_val(src.get("speed", 16), "header")
    events = [dict(e) for e in src.get("events", [])]
    if src.get("banner", True) and not any(
            e.get("op") == "text" and e.get("dist", 0) == 0 for e in events):
        events = [dict(e) for e in DEFAULT_BANNER] + events
    # A boss's "music": switch when it appears, back to main when it dies
    withmusic = []
    for e in events:
        if e.get("op") == "boss" and "music" in e:
            withmusic.append({"dist": e.get("dist", 0), "op": "music",
                              "name": e["music"], "_boss_music": True})
        withmusic.append(e)
    events = withmusic
    songs = {e["name"].lower() for e in events
             if e.get("op") == "music" and isinstance(e.get("name"), str)} - {"main"}
    if len(songs) > MUSIC_MAX:
        raise LevelError(f"a level can use {MUSIC_MAX} songs besides main ({len(songs)} here)")
    if "backdrop" in src:       # the level's starting backdrop
        events = [{"dist": 0, "op": "backdrop", "name": src["backdrop"]}] + events
    bnames = backdrop_names(src, events)
    BACKDROPS.clear()
    BACKDROPS.update({n: i + 1 for i, n in enumerate(bnames)})
    btab = b""
    if bnames:
        btab = bytearray([len(bnames)])
        for n in bnames:
            path = ("BACK/" + backdrop_file(n)).encode()
            btab += struct.pack("<H", len(path)) + path
        btab = bytes(btab)
    paths = src.get("paths", {})
    PATH_INDEX.clear()
    PATH_INDEX.update({name: i for i, name in enumerate(paths)})
    # Stable sort keeps authoring order for events at the same distance
    order = sorted(range(len(events)), key=lambda i: events[i].get("dist", 0))

    # Layout: header, path table, paths, boss body tables, events
    blobs = [compile_path(name, p) for name, p in paths.items()]
    ptab, pdata = bytearray(), bytearray()
    if blobs:
        ptab_off = HEADER_SIZE
        off = ptab_off + 2 + 2 * len(blobs)
        ptab += struct.pack("<H", len(blobs))
        for b in blobs:
            ptab += struct.pack("<H", off)
            pdata += b
            off += len(b)
    else:
        ptab_off = 0
    bdata = bytearray()
    bbase = HEADER_SIZE + len(ptab) + len(pdata)
    for i in order:
        ev = events[i]
        if ev.get("op") == "boss":
            name = ev.get("path")
            if name not in paths:
                raise LevelError(f"event {i}: unknown path '{name}'")
            ev["_body_off"] = bbase + len(bdata)
            bdata += compile_boss_body(name, paths[name], ev.get("segments", 5),
                                       ev.get("overlap", 0.4))
            if "palette" in ev or "damage_palette" in ev:
                ev["_pal_off"] = bbase + len(bdata)
                bdata += compile_boss_palette(ev, i)
    body = bytearray()
    for i in order:
        ev = events[i]
        dist = ev.get("dist", 0)
        if not 0 <= dist <= 0xFFFF:
            raise LevelError(f"event {i}: dist must be 0-65535")
        op, params = encode_event(ev, i)
        body += struct.pack("<HBB", dist, op, 4 + len(params)) + params
    if not events or events[order[-1]].get("op") not in ("end", "loop"):
        last = events[order[-1]].get("dist", 0) if events else 0
        body += struct.pack("<HBB", last, OP_END, 4)
    first_event = bbase + len(bdata)
    end = HEADER_SIZE + len(ptab) + len(pdata) + len(bdata) + len(body)
    eset_off = end if eset else 0
    sset_off = end + len(eset) if sset else 0
    bd_off = end + len(eset) + len(sset) if btab else 0
    header = MAGIC + struct.pack("<BBHHHHHH", VERSION, theme, speed, first_event, ptab_off,
                                 eset_off, sset_off, bd_off)
    data = header + ptab + pdata + bdata + body + eset + sset + btab
    if len(data) > MAX_SIZE:
        raise LevelError(f"level is {len(data)} bytes, max {MAX_SIZE}")
    return bytes(data)


def dump(data):
    names = {OP_END: "END", OP_SPEED: "SPEED", OP_AMBIENT: "AMBIENT",
             OP_PLACE: "PLACE", OP_THEME: "THEME", OP_LOOP: "LOOP", OP_WAVE: "WAVE",
             OP_FORMATION: "FORMATION", OP_BOSS: "BOSS", OP_WAIT_BOSS: "WAIT_BOSS",
             OP_TEXT: "TEXT", OP_BACKDROP: "BACKDROP", OP_MUSIC: "MUSIC"}
    ver, theme, speed, first, ptab, eset, sset, bd = struct.unpack_from("<BBHHHHHH", data, 4)
    print(f"header: v{ver} theme={theme} speed={speed} first=${first:04X} "
          f"paths=${ptab:04X} size={len(data)}")
    if eset:
        n, p, files = data[eset], eset + 1, []
        for _ in range(n):
            ln = struct.unpack_from("<H", data, p)[0]
            files.append(data[p + 2:p + 2 + ln].decode())
            p += 2 + ln
        print(f"  enemy set at ${eset:04X}: {', '.join(files)}")
    else:
        print("  enemy set: engine default (ship, robot, trident)")
    if sset:
        n, p, files = data[sset], sset + 1, []
        for _ in range(n):
            ln = struct.unpack_from("<H", data, p)[0]
            files.append(data[p + 2:p + 2 + ln].decode())
            p += 2 + ln
        print(f"  scenery set at ${sset:04X}: {', '.join(files)}")
    else:
        print("  scenery set: engine default (tree, rock, bush)")
    if ptab:
        n = struct.unpack_from("<H", data, ptab)[0]
        for i in range(n):
            po = struct.unpack_from("<H", data, ptab + 2 + 2 * i)[0]
            frames, loop = struct.unpack_from("<HH", data, po)
            fires = [f for f in range(frames) if data[po + 4 + 4 * f + 3] & 1]
            print(f"  path {i} at ${po:04X}: {frames} frames, loop "
                  f"{'none' if loop == 0xFFFF else loop}, fire at {fires}")
    p = first
    if bd:
        n, q, files = data[bd], bd + 1, []
        for _ in range(n):
            ln = struct.unpack_from("<H", data, q)[0]
            files.append(data[q + 2:q + 2 + ln].decode())
            q += 2 + ln
        print(f"  backdrops at ${bd:04X}: {', '.join(files)} (1-{n}; 0 = mountains)")
    while p < (eset or sset or bd or len(data)):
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
