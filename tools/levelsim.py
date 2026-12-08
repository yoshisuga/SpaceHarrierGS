#!/usr/bin/env python3
"""Level simulator: plays a compiled level (.LVL bytes) frame by frame the
way the engine does, for the editor's preview and for checking levels
without MAME.

Usage: python3 tools/levelsim.py levels/level1.json [--frames N] [--at F]
       python3 tools/levelsim.py levels/x.json --check test/levelprobe.jsonl

It mirrors, per frame (App.Main.s, Shape_Action and the main loop):
  scenery slots 0-7 move closer by ScrollSpeed (z), freed when z < 0
  RunLevel       distance += speed/16, fires every event reached
  AmbientSpawn   random scenery (same LFSR as the engine, see below)
  WaveEnemy      enemy slots 8-15 on paths: delay, sample, free at the end
  BossUpdate     dragon body segments from the body table
and projects every object like Print_Shape (DecZ4, Decalage_Y, fly floor).

Not simulated: the player (no shots, hits or deaths: enemies always fly
their whole path), enemy bullets, explosions and the camera (x is relative
to Coordonnee_X, the Harrier stays centred). The random numbers match the
engine only until something else draws from them (shots, explosions), so
ambient scenery is "the same kind", not always the same trees.
"""
import argparse
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import levelc  # noqa: E402
import sprites  # noqa: E402

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")

(OP_END, OP_SPEED, OP_AMBIENT, OP_PLACE, OP_THEME, OP_LOOP, OP_WAVE, OP_FORMATION,
 OP_BOSS, OP_WAIT_BOSS, OP_TEXT, OP_BACKDROP) = range(12)
OP_NAMES = ["end", "speed", "ambient", "place", "theme", "loop", "wave", "formation",
            "boss", "wait_boss", "text", "backdrop"]
MSG_MAX = 4

FREE = 0xFFFF
RESERVED = 0xFFFE
SCENERY_END, ENEMY_START, BULLET_START = 8, 8, 16
SPEED_MIN, SPEED_MAX = 1, 48
AMB_RESERVE = 2
DRAGON_HEAD, DRAGON_BODY, DRAGON_BODY_B = 0x87, 0x88, 0x89
EXPLO = 0x82
HORIZON_ROW = 139          # Ligne_Damier with the Harrier at its start row


def s8(v):
    return v - 256 if v & 0x80 else v


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


class Rand:
    """The engine's ALEA (16-bit Galois LFSR) and Rand8 (8 steps)."""

    def __init__(self, seed=0x3ACE):
        self.seed = seed

    def alea(self):
        c = self.seed & 1
        self.seed >>= 1
        if c:
            self.seed ^= 0xD008
        return self.seed

    def rand8(self):
        for _ in range(8):
            a = self.alea()
        return a & 0xFF


def set_types(data, off, key):
    """The sprite types (sprites/*.json dicts) of a compiled level's
    "enemies" or "scenery" set table at `off` (0 = the engine default)."""
    reg = sprites.registry()
    if not off:
        default = levelc.DEFAULT_ENEMIES if key == "enemies" else levelc.DEFAULT_SCENERY
        return [reg[n] for n in default]
    by_file = {"SPR/" + t["file"]: t for t in reg.values()}
    n, p, out = data[off], off + 1, []
    for _ in range(n):
        ln = struct.unpack_from("<H", data, p)[0]
        out.append(by_file.get(data[p + 2:p + 2 + ln].decode()))
        p += 2 + ln
    return out


class Obj:
    __slots__ = ("depth", "nature", "x", "alt", "z")

    def __init__(self):
        self.depth, self.nature, self.x, self.alt, self.z = FREE, 0, 0, 0, 0


class Enemy:
    __slots__ = ("path", "frame", "delay", "xofs", "altofs", "mirror", "open", "last")

    def __init__(self):
        self.path = 0
        self.frame = self.delay = self.xofs = self.altofs = self.mirror = 0
        self.open = self.last = 0


class Sim:
    def __init__(self, data):
        self.d = data
        if data[:4] != levelc.MAGIC:
            raise ValueError("not a compiled level")
        (_, self.theme, speed, self.first, self.ptab,
         self.eset, self.sset, self.bdset) = struct.unpack_from("<BBHHHHHH", data, 4)
        # backdrop index -> name (0 = FTA's mountains)
        self.backdrop_names = ["mountains"]
        if self.bdset:
            q = self.bdset + 1
            for _ in range(data[self.bdset]):
                ln = struct.unpack_from("<H", data, q)[0]
                self.backdrop_names.append(
                    data[q + 2:q + 2 + ln].decode().split("/")[-1][:-3].lower())
                q += 2 + ln
        self.backdrop = 0
        # scenery nature -> depth sizes (spawn depth = depths - 1), from
        # the level's scenery set (sprites/*.json)
        self.scenery_depths = {levelc.SSLOT_NATURES[i]: t["depths"]
                               for i, t in enumerate(set_types(data, self.sset, "scenery"))}
        self.speed = min(max(speed, SPEED_MIN), SPEED_MAX)
        self.evt = self.first
        self.evt_on = True
        self.step = self.frac = 0
        self.objs = [Obj() for _ in range(BULLET_START)]
        self.en = [Enemy() for _ in range(8)]
        self.rand = Rand()
        self.amb_density = self.amb_spread = 0
        self.amb = []                      # (type, cum, altmin, altmax)
        self.boss = None                   # dict while a boss is active
        self.msgs = []                     # on-screen text: dicts, as LevelText
        self.shown = []                    # text drawn this frame
        self.frame_no = 0
        self.fired = []                    # events fired this frame

    # ------------------------------------------------------------ helpers
    def w(self, off):
        return struct.unpack_from("<H", self.d, off)[0]

    def b(self, off):
        return self.d[off]

    # ------------------------------------------------------------ frame
    def tick(self):
        self.frame_no += 1
        self.fired = []
        amb_free = 0
        for o in self.objs[:SCENERY_END]:
            if o.depth & 0x8000:
                amb_free += 1
                continue
            z = o.z - self.speed
            if z < 0:
                o.depth = FREE
            else:
                o.z = z
                o.depth = z >> 4
        self.amb_free = amb_free
        self.run_level()
        self.ambient_spawn()
        for i in range(8):
            if self.en[i].path:
                self.wave_enemy(i)
        self.boss_update()
        self.update_text()

    # ------------------------------------------------------------ text
    def level_text(self, x):
        row, col, colour = self.b(x + 4), self.b(x + 5), self.b(x + 6) & 15
        font = "title" if self.b(x + 7) & 1 else "small"
        frames = self.w(x + 8) or FREE
        end = self.d.index(0, x + 10)
        text = self.d[x + 10:end][:32].decode("ascii", "replace")
        for i, m in enumerate(self.msgs):
            if m["row"] == row:
                break
        else:
            if len(self.msgs) >= MSG_MAX:
                return                     # all in use: dropped
            i = len(self.msgs)
            self.msgs.append(None)
        if not text:
            del self.msgs[i]
            return
        self.msgs[i] = {"row": row, "col": col, "colour": colour, "timer": frames,
                        "text": text, "font": font}

    def update_text(self):
        self.shown = [{k: m[k] for k in ("row", "col", "colour", "text", "font")} for m in self.msgs]
        for m in self.msgs:
            if m["timer"] != FREE:
                m["timer"] -= 1
        self.msgs = [m for m in self.msgs if m["timer"]]

    # ------------------------------------------------------------ RunLevel
    def run_level(self):
        t = self.frac + self.speed
        self.frac = t & 15
        self.step = (self.step + (t >> 4)) & 0xFFFF
        while self.evt_on:
            x = self.evt
            if x + 4 > len(self.d):
                self.evt_on = False
                return
            dist, op, ln = struct.unpack_from("<HBB", self.d, x)
            if dist > self.step:
                return
            if op == OP_WAIT_BOSS and self.boss:
                return              # held until the boss is destroyed or leaves
            if ln < 4 or op == OP_END:
                self.fired.append((x, "end"))
                self.evt_on = False
                return
            self.fired.append((x, OP_NAMES[op] if op < len(OP_NAMES) else op))
            if op == OP_LOOP:
                self.evt = self.first
                self.step = self.frac = 0
                return
            if op == OP_SPEED:
                self.speed = min(max(self.w(x + 4), SPEED_MIN), SPEED_MAX)
            elif op == OP_THEME:
                if self.b(x + 4) < levelc.NUM_THEMES:
                    self.theme = self.b(x + 4)
            elif op == OP_AMBIENT:
                self.amb_density = self.b(x + 4)
                self.amb_spread = min(self.b(x + 5), 127)
                n = min(self.b(x + 6), levelc.MAX_MIX)
                self.amb = [tuple(self.d[x + 8 + 4 * i:x + 12 + 4 * i]) for i in range(n)]
            elif op == OP_PLACE:
                self.spawn_scenery(self.b(x + 4), s16(self.w(x + 6)), self.b(x + 8))
            elif op in (OP_WAVE, OP_FORMATION):
                self.level_wave(x, op == OP_FORMATION)
            elif op == OP_BOSS:
                self.level_boss(x)
            elif op == OP_TEXT:
                self.level_text(x)
            elif op == OP_BACKDROP:
                if self.b(x + 4) < len(self.backdrop_names):
                    self.backdrop = self.b(x + 4)
            self.evt = x + ln

    def spawn_scenery(self, typ, x, alt):
        for o in self.objs[:SCENERY_END]:
            if o.depth & 0x8000:
                self.amb_free -= 1
                o.nature, o.alt, o.x = typ, alt, x
                o.depth = self.scenery_depths.get(typ, 11) - 1   # 11: empty slot
                o.z = (o.depth << 4) | 15
                return True
        return False

    def ambient_spawn(self):
        if not self.amb_density or not self.amb:
            return
        tries = self.amb_free - AMB_RESERVE
        r = self.rand
        for _ in range(max(tries, 0)):
            if r.rand8() >= self.amb_density:
                continue
            pick = r.rand8()
            entry = self.amb[-1]
            for e in self.amb[:-1]:
                if e[1] > pick:
                    entry = e
                    break
            typ, _, amin, amax = entry
            rng = (amax - amin) & 0xFF
            alt = amin
            if rng:
                rng += 1
                alt += r.rand8() if rng >= 256 else (r.rand8() * rng) >> 8
            a = r.rand8()
            bell = (a + r.rand8()) >> 1
            x = ((bell * 2 * self.amb_spread) >> 8) - self.amb_spread
            self.spawn_scenery(typ, x, alt & 0xFFFF)

    # ------------------------------------------------------------ waves
    def path_off(self, idx):
        if not self.ptab or idx >= self.w(self.ptab):
            return None
        return self.w(self.ptab + 2 + 2 * idx)

    def reserve(self, slot, nature, path, delay, x, altofs, mirror):
        o, e = self.objs[slot], self.en[slot - ENEMY_START]
        o.nature, o.depth, o.alt, o.x = nature, RESERVED, 0, 0
        e.path, e.frame, e.delay = path, 0, delay
        e.xofs, e.altofs, e.mirror, e.open = x, altofs, mirror, 0

    def free_enemy_slot(self):
        for s in range(ENEMY_START, BULLET_START):
            if self.objs[s].depth == FREE and not self.en[s - ENEMY_START].path:
                return s
        return None

    def level_wave(self, x, form):
        path = self.path_off(self.b(x + 5))
        if path is None:
            return
        nature, count = self.b(x + 4), self.b(x + 6)
        if form:
            rec = x + 8
            for _ in range(count):
                s = self.free_enemy_slot()
                if s is None:
                    return
                self.reserve(s, nature, path, self.b(rec + 3) + 1, s16(self.w(rec)),
                             s8(self.b(rec + 2)), self.b(rec + 4))
                rec += 6
            return
        interval, dx, flags = self.b(x + 7), s8(self.b(x + 8)), self.b(x + 9)
        wx, delay = s16(self.w(x + 10)), 1
        for m in range(count):
            mir = 1 if flags & 1 else (m & 1 if flags & 2 else 0)
            s = self.free_enemy_slot()
            if s is None:
                return
            self.reserve(s, nature, path, delay, wx, 0, mir)
            delay += interval
            wx += dx

    def wave_enemy(self, i):
        e, o = self.en[i], self.objs[ENEMY_START + i]
        if e.delay:
            e.delay -= 1
            if e.delay:
                return
        count = self.w(e.path)
        if e.frame >= count:
            o.depth = FREE
            e.path = 0
            return
        p = e.path + 4 + 4 * e.frame
        e.last = e.frame
        flags = self.b(p + 3)
        e.open = (flags >> 1) & 1
        alt = min(max(self.b(p + 1) + e.altofs, 0), 255)
        x = s8(self.b(p))
        if e.mirror:
            x = -x
        o.x, o.alt, o.z = x + e.xofs, alt, self.b(p + 2)
        o.depth = o.z >> 4
        nxt = e.frame + 1
        if nxt >= count:
            loop = self.w(e.path + 2)
            nxt = loop if loop != 0xFFFF else count
        e.frame = nxt

    # ------------------------------------------------------------ boss
    def level_boss(self, x):
        if self.boss:
            return
        path = self.path_off(self.b(x + 5))
        if path is None:
            return
        segs = self.b(x + 6)
        for start in range(ENEMY_START, BULLET_START):
            if start + segs >= BULLET_START:
                return
            if all(self.objs[s].depth == FREE and not self.en[s - ENEMY_START].path
                   for s in range(start, start + segs + 1)):
                break
        else:
            return
        for s in range(start + 1, start + segs + 1):
            o = self.objs[s]
            o.nature, o.depth, o.alt, o.z, o.x = DRAGON_BODY, RESERVED, 0, 0, 0
        bx = s16(self.w(x + 8))
        self.reserve(start, self.b(x + 4), path, 1, bx, 0, 0)
        self.boss = {"head": start, "segs": segs, "xofs": bx, "body": self.w(x + 10),
                     "health": self.b(x + 7)}

    def boss_update(self):
        bs = self.boss
        if not bs:
            return
        head = self.objs[bs["head"]]
        if head.nature != DRAGON_HEAD:
            return
        if head.depth == FREE:
            for s in range(bs["head"] + 1, bs["head"] + bs["segs"] + 1):
                self.objs[s].depth = FREE
            self.boss = None
            return
        if head.depth == RESERVED:
            return
        ent = bs["body"] + 3 + self.en[bs["head"] - ENEMY_START].last * bs["segs"] * 4
        for k in range(bs["segs"]):
            o = self.objs[bs["head"] + 1 + k]
            if o.nature in (DRAGON_BODY, DRAGON_BODY_B):
                o.x = s8(self.b(ent)) + bs["xofs"]
                o.alt, o.z = self.b(ent + 1), self.b(ent + 2)
                o.depth = o.z >> 4
                o.nature = DRAGON_BODY_B if self.b(ent + 3) & 1 else DRAGON_BODY
            ent += 4

    # ------------------------------------------------------------ output
    def snapshot(self):
        out = []
        for s, o in enumerate(self.objs):
            if o.depth & 0x8000:
                continue
            rec = {"slot": s, "nature": o.nature, "x": s16(o.x & 0xFFFF), "alt": o.alt,
                   "z": o.z, "depth": o.depth}
            if s >= ENEMY_START:
                rec["open"] = self.en[s - ENEMY_START].open
            out.append(rec)
        return out

    def done(self):
        return (not self.evt_on and not self.boss
                and all(o.depth & 0x8000 for o in self.objs)
                and not any(e.path for e in self.en))


def simulate(data, frames=None, max_frames=6000, tail=60):
    """Run a compiled level. Returns per-frame dicts. Without `frames`,
    runs until the level has ended and the screen is empty (plus `tail`
    frames), or max_frames (looping levels)."""
    sim, out, empty = Sim(data), [], 0
    limit = frames or max_frames
    while sim.frame_no < limit:
        sim.tick()
        out.append({"n": sim.frame_no, "step": sim.step, "speed": sim.speed,
                    "theme": sim.theme, "events": [e for _, e in sim.fired],
                    "boss": bool(sim.boss), "objs": sim.snapshot(),
                    "text": sim.shown,
                    "backdrop": sim.backdrop_names[sim.backdrop]})
        if frames is None and sim.done():
            empty += 1
            if empty > tail:
                break
    return out


# ---------------------------------------------------------------- projection

def dragon_frames():
    """Dragon frame sizes (offset, rows, bytes) per nature from App.Main.s."""
    import re
    src = open(os.path.join(ROOT, "App.Main.s")).read()
    out = {}
    for nat, label, n in ((DRAGON_HEAD, "Tbl_Face", 16), (DRAGON_BODY, "Tbl_Mid", 15),
                          (DRAGON_BODY_B, "Tbl_Back", 16)):
        block = src.split("\n" + label + "\n", 1)[1]
        rows = re.findall(r"^\s+da\s+([$\w]+),\s*([$\w]+),\s*([$\w]+)", block, re.M)[:n]
        conv = lambda v: int(v[1:], 16) if v.startswith("$") else int(v)
        out[nat] = [(conv(a), conv(b), conv(c)) for a, b, c in rows]
    return out


def project(obj, sizes, horizon=HORIZON_ROW):
    """Print_Shape's screen box for an object: (col bytes, top row, bytes,
    rows), or None when the engine skips it. `sizes` = (frames list of
    (rows, bytes), fly)."""
    frames, fly = sizes
    d4 = levelc.enemy_dec4(obj["slot"], obj["depth"], obj["z"])
    rows, nbytes = frames
    x = obj["x"]
    proj = min(abs(x), 255) * d4 >> 6
    col = (-proj if x < 0 else proj) + 0x40 - (nbytes >> 1)
    if not -32 <= col < 0x80:
        return None
    alt = obj["alt"] & 0xFF
    ascale = max(d4, 48) if fly else d4
    altoff = (alt * ascale) >> 7 if alt else 0
    row = (horizon + (d4 >> 2) - rows - altoff) & 0xFF
    if row >= 200:
        return None
    return col, row, nbytes, rows


# ---------------------------------------------------------------- check

def check(data, probe):
    """Compare the simulation with a MAME probe trace (probe_trace: true):
    per frame, every enemy slot's state. Returns (frames compared, errors)."""
    sim = Sim(data)
    errs, n = [], 0
    for line in open(probe):
        r = json.loads(line)
        if r.get("type") != "frame":
            continue
        while sim.frame_no < r["n"]:
            sim.tick()
        if r.get("dead") or any(o["nature"] == EXPLO for o in r["objs"]
                                if ENEMY_START <= o["slot"] < BULLET_START):
            break           # the player changed the game (hit or shot): not simulated
        n += 1
        if sim.step != r["step"]:
            errs.append(f"frame {r['n']}: step {sim.step} != engine {r['step']}")
        mine = {o["slot"]: o for o in sim.snapshot()}
        for eo in r["objs"]:
            s = eo["slot"]
            if not ENEMY_START <= s < BULLET_START or eo["depth"] >= RESERVED:
                if s in mine and ENEMY_START <= s < BULLET_START:
                    errs.append(f"frame {r['n']} slot {s}: sim has it, engine free")
                continue
            m = mine.get(s)
            got = (eo["nature"], s16((eo["hori"] - r["cx"]) & 0xFFFF), eo["alt"], eo["z"],
                   eo["depth"])
            if m is None:
                errs.append(f"frame {r['n']} slot {s}: engine {got}, sim free")
                continue
            want = (m["nature"], m["x"], m["alt"], m["z"], m["depth"])
            if got != want:
                errs.append(f"frame {r['n']} slot {s}: engine {got} sim {want}")
    return n, errs


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("source", help="level .json (compiled here) or .LVL")
    ap.add_argument("--frames", type=int)
    ap.add_argument("--at", type=int, help="print the objects at this frame")
    ap.add_argument("--check", help="compare with a MAME probe trace (jsonl)")
    a = ap.parse_args()
    if a.source.endswith(".json"):
        data = levelc.compile_level(json.load(open(a.source)))
    else:
        data = open(a.source, "rb").read()
    if a.check:
        n, errs = check(data, a.check)
        for e in errs[:30]:
            print(e)
        print(f"{n} frames compared, {len(errs)} differences")
        sys.exit(1 if errs or not n else 0)
    frames = simulate(data, a.frames)
    for f in frames:
        if f["events"]:
            print(f"frame {f['n']:5d} step {f['step']:5d}: {', '.join(f['events'])}")
        if a.at == f["n"]:
            for o in f["objs"]:
                print("   ", o)
    print(f"{len(frames)} frames")


if __name__ == "__main__":
    main()
