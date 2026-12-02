#!/usr/bin/env python3
"""Check a level boss frame by frame against the compiled level.

Usage: python3 tools/check_boss.py level.LVL probe.jsonl level.json [snapdir]

Needs a trace ("probe_trace": true). Checks:
  - the head follows its path (x relative to the camera + boss x, alt, Z)
  - every body segment is exactly where the compiled body table says for
    the head's path frame (x, alt, Z, depth) and uses the right sprite set
    (Mid = $88 approaching, Back = $89 moving away)
  - the chain is contiguous on screen, two ways: the spacing between
    neighbouring segment centres (from the same projection as the compiler)
    and, with snapdir, the real screenshots: the pixels drawn in the
    dragon's area must form ONE connected blob
  - BossHealth drops by one per hit; at 0 the head and every body segment
    explode in the same frame ("expect_boss_killed": true)
Exit status 1 on any failure.
"""
import json
import os
import struct
import sys

sys.path.insert(0, os.path.dirname(__file__))
import levelc  # noqa: E402  (projection + sprite widths, same as the compiler)

HEAD, BODY, BODY_B, EXPLO = 0x87, 0x88, 0x89, 0x82
ENEMY_SLOTS = range(8, 16)


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


def load(lvl):
    data = open(lvl, "rb").read()
    first, ptab = struct.unpack_from("<HH", data, 8)
    paths = []
    for i in range(struct.unpack_from("<H", data, ptab)[0]):
        po = struct.unpack_from("<H", data, ptab + 2 + 2 * i)[0]
        n, loop = struct.unpack_from("<HH", data, po)
        paths.append({"n": n, "loop": loop,
                      "frames": [struct.unpack_from("<bBBB", data, po + 4 + 4 * f) for f in range(n)]})
    p = first
    while p < len(data):
        dist, op, ln = struct.unpack_from("<HBB", data, p)
        if op == 8:
            btype, path, segs, health, x, boff = struct.unpack_from("<BBBBhH", data, p + 4)
            bsegs, bframes = struct.unpack_from("<BH", data, boff)
            table = [[struct.unpack_from("<bBBB", data, boff + 3 + 4 * (f * bsegs + k))
                      for k in range(bsegs)] for f in range(bframes)]
            return dict(dist=dist, type=btype, path=paths[path], segs=segs, health=health,
                        x=x, table=table)
        p += ln
    sys.exit("no BOSS event in the level")


def path_frame(path, k):
    if k < path["n"]:
        return k
    if path["loop"] == 0xFFFF:
        return None
    span = path["n"] - path["loop"]
    return path["loop"] + (k - path["n"]) % span


def sprite_box(o, shot, natures):
    """Engine's screen box of a dragon sprite (Print_Shape's projection), in
    snapshot pixels: [x0, y0, x1, y1]."""
    sizes = {HEAD: levelc.HEAD_SZ, BODY: levelc.BODY_SZ, BODY_B: levelc.BACK_SZ}[o["nature"]]
    d = o["depth"]
    w, h = sizes[min(d, len(sizes) - 1)]
    d4 = levelc.enemy_dec4(o["slot"], d, o.get("z", d * 16))
    dx = s16((o["hori"] - shot["cx"]) & 0xFFFF)
    proj = min(abs(dx), 255) * d4 >> 6
    col = (-proj if dx < 0 else proj) + 64 - (w // 2 >> 1)
    row = (shot["ligne"] + (d4 >> 2) - h - (((o["alt"] & 0xFF) * d4) >> 7)) & 0xFF
    x0, y0 = 32 + 4 * col, 16 + row
    return [x0, y0, x0 + 2 * w, y0 + h]


def visual_contiguity(log, snapdir, boss):
    """Count connected blobs of drawn pixels in the dragon's area."""
    from PIL import Image
    shots = [json.loads(l) for l in open(log) if '"type":"shot"' in l]
    clean = next((s for s in shots if not any(o["slot"] in ENEMY_SLOTS for o in s["objs"])), None)
    if not clean:
        print("visual: no clean reference frame (capture step 1)")
        return []
    ref = Image.open(os.path.join(snapdir, f"{clean['index']:04d}.png")).convert("RGB").load()
    fails = []
    for sh in shots:
        objs = [o for o in sh["objs"] if o["slot"] in ENEMY_SLOTS and o["depth"] < 16
                and o["nature"] in (HEAD, BODY, BODY_B)]
        if len(objs) != boss["segs"] + 1 or sh["cx"] != clean["cx"] or sh["ligne"] != clean["ligne"]:
            continue                       # not the whole dragon, or the view moved
        boxes = [sprite_box(o, sh, None) for o in objs]
        hx0 = 32 + 4 * sh["hcol"]
        harrier = [hx0, 16 + sh["hrow"], hx0 + 64, 16 + sh["hrow"] + 48]
        ub = [min(b[0] for b in boxes), min(b[1] for b in boxes),
              max(b[2] for b in boxes), max(b[3] for b in boxes)]
        if (ub[0] < harrier[2] and harrier[0] < ub[2] and ub[1] < harrier[3] and harrier[1] < ub[3]):
            print(f"  visual step {sh['step']}: Harrier overlaps the dragon, not checked")
            continue
        img = Image.open(os.path.join(snapdir, f"{sh['index']:04d}.png")).convert("RGB").load()
        inside = lambda x, y: any(b[0] <= x < b[2] and b[1] <= y < b[3] for b in boxes)
        mask = {(x, y) for y in range(max(16, ub[1]), min(216, ub[3]))
                for x in range(max(32, ub[0]), min(544, ub[2]))
                if inside(x, y) and img[x, y] != ref[x, y]}
        blobs, seen = [], set()
        for p0 in mask:
            if p0 in seen:
                continue
            stack, n = [p0], 0
            seen.add(p0)
            while stack:
                x, y = stack.pop()
                n += 1
                for dx in (-2, -1, 0, 1, 2):          # up to 2px apart = touching
                    for dy in (-2, -1, 0, 1, 2):
                        q = (x + dx, y + dy)
                        if q in mask and q not in seen:
                            seen.add(q)
                            stack.append(q)
            if n >= 40:                               # ignore art specks
                blobs.append(n)
        status = "one piece" if len(blobs) == 1 else f"{len(blobs)} separate pieces {sorted(blobs, reverse=True)}"
        print(f"  visual step {sh['step']}: {status}")
        if len(blobs) > 1:
            fails.append(f"  step {sh['step']}: the dragon is drawn in {len(blobs)} pieces")
    return fails


def check_palette(frames, spec):
    """With a boss "palette": while the boss is alive its slots show one of
    the colour sets (in a ground and a sky palette, the same set in both),
    cycling through all of them; once it has gone they're back to the
    colours from before it appeared."""
    ev = next(e for e in spec["events"] if e.get("op") == "boss")
    by_damage = "damage_palette" in ev
    if not ("palette" in ev or by_damage) or "palette0" not in frames[0]:
        return []
    sets = ev["damage_palette"] if by_damage else ev["palette"]
    sets = sets if isinstance(sets, list) else [sets]
    health = ev.get("health", 10)
    want = [{int(k, 16): int(v.lstrip("#"), 16) for k, v in st.items()} for st in sets]
    slots = sorted(want[0])
    before = [frames[0]["palette0"][i] for i in slots]
    fails, seen, alive_seen = [], set(), False
    for f in frames:
        g = [f["palette0"][i] for i in slots]
        sky = [f["palette10"][i] for i in slots]
        if f["BossActive"]:
            alive_seen = True
            match = [k for k, st in enumerate(want) if g == [st[i] for i in slots]]
            if by_damage:
                # the set for the hits taken (BossHealth is read with the
                # palette in the same frame)
                stage = (health - f["BossHealth"]) * len(want) // health
                if match != [stage] and stage in match:
                    match = [stage]
                if stage not in match:
                    fails.append(f"  frame {f['n']}: {health - f['BossHealth']} hits taken, "
                                 f"palette set {match}, want {stage}")
            if not match or g != sky:
                fails.append(f"  frame {f['n']}: boss palette slots {g} (sky {sky}), want one of "
                             f"{[[st[i] for i in slots] for st in want]}")
            seen.update(match)
        elif alive_seen and g != before:
            fails.append(f"  frame {f['n']}: boss gone but slots {g}, were {before}")
    print(f"palette: slots {[f'{i:X}' for i in slots]} showed sets {sorted(seen)} of {len(want)}; "
          f"original {before}")
    if alive_seen and len(seen) != len(want) and not by_damage:
        fails.append(f"  palette: only sets {sorted(seen)} of {len(want)} were shown")
    if by_damage and spec.get("expect_boss_killed") and len(seen) != len(want):
        fails.append(f"  damage palette: only sets {sorted(seen)} of {len(want)} were shown "
                     "before it died")
    return fails[:10]


def check_deflect(frames, spec):
    """Shots that hit the body glance off: a player bullet (slots 16-19)
    that moves sideways and climbs by the deflection step, and no body
    segment ever explodes from it."""
    defl, prev = 0, {}
    for f in frames:
        cur = {o["slot"]: o for o in f["objs"] if 16 <= o["slot"] < 20 and o["depth"] < 16}
        for slot, o in cur.items():
            p = prev.get(slot)
            if p and o["alt"] - p["alt"] == 14 and o["hori"] != p["hori"]:
                defl += 1
        prev = cur
    print(f"deflected shot frames: {defl}")
    if spec.get("expect_deflect") and not defl:
        return ["  no shot was deflected off the body"]
    return []


def main():
    lvl, log, spec_path = sys.argv[1:4]
    spec = json.load(open(spec_path))
    boss = load(lvl)
    frames = [json.loads(l) for l in open(log) if '"type":"frame"' in l]
    if not frames:
        sys.exit("no frame trace in the log (set \"probe_trace\": true)")
    fails = []
    head_start, head_slot = None, None
    worst_gap, checked, killed_at = -999.0, 0, None
    prev_health, prev_active = None, 0
    for f in frames:
        objs = {o["slot"]: o for o in f["objs"] if o["slot"] in ENEMY_SLOTS}
        if head_slot is None:
            for slot, o in objs.items():
                if o["nature"] == HEAD and o["depth"] < 16:
                    head_slot, head_start = slot, f["n"]
        # health and kill
        if (prev_health is not None and f["BossHealth"] != prev_health
                and f["BossActive"] and prev_active):          # not at spawn
            # (several shots can land in the same frame)
            if not 0 <= f["BossHealth"] < prev_health:
                fails.append(f"  frame {f['n']}: BossHealth {prev_health} -> {f['BossHealth']}")
        prev_health = f["BossHealth"]
        prev_active = f["BossActive"]
        if head_slot is None:
            continue
        h = objs.get(head_slot)
        if h and h["nature"] == EXPLO and killed_at is None:
            killed_at = f["n"]
            body_states = [objs.get(head_slot + k) for k in range(1, boss["segs"] + 1)]
            if any(b is None or b["nature"] != EXPLO for b in body_states):
                fails.append(f"  frame {f['n']}: head exploded but not every body segment did")
            if f["BossHealth"] != 0 or f["BossActive"]:
                fails.append(f"  frame {f['n']}: boss exploded with health {f['BossHealth']}")
        if not h or h["nature"] != HEAD or h["depth"] >= 16:
            continue
        pf = path_frame(boss["path"], f["n"] - head_start)
        if pf is None:
            continue
        sx, salt, sz, _ = boss["path"]["frames"][pf]
        got = (s16((h["hori"] - f["cx"]) & 0xFFFF), h["alt"], h["z"])
        want = (sx + boss["x"], salt, sz)
        if got != want:
            fails.append(f"  frame {f['n']} head: x/alt/z {got}, path frame {pf} says {want}")
        # body
        chain = [((want[0], salt, sz / 16), levelc.width_at(levelc.HEAD_W, (0, 0, sz / 16)))]
        for k in range(1, boss["segs"] + 1):
            b = objs.get(head_slot + k)
            tx, talt, tz, away = boss["table"][pf][k - 1]
            if not b or b["nature"] not in (BODY, BODY_B):
                fails.append(f"  frame {f['n']}: body segment {k} missing")
                continue
            got = (s16((b["hori"] - f["cx"]) & 0xFFFF), b["alt"], b["z"], b["depth"], b["nature"])
            want_b = (tx + boss["x"], talt, tz, tz >> 4, BODY_B if away else BODY)
            if got != want_b:
                fails.append(f"  frame {f['n']} segment {k}: {got}, table says {want_b}")
            chain.append(((want_b[0], talt, tz / 16), levelc.width_at(levelc.BODY_W, (0, 0, tz / 16))))
        # contiguity on screen: gap between centres minus average width
        for (a, aw), (b, bw) in zip(chain, chain[1:]):
            apx, apy = levelc.screen_pos(a)     # ground points, as the compiler
            bpx, bpy = levelc.screen_pos(b)
            gap = ((apx - bpx) ** 2 + (apy - bpy) ** 2) ** 0.5 - (aw + bw) / 2
            worst_gap = max(worst_gap, gap)
            checked += 1
            # (the screenshots are the real test; this estimate rounds, so
            # allow 2px before calling it a gap)
            if gap > 2.0:
                fails.append(f"  frame {f['n']}: {gap:.1f}px gap in the chain (not contiguous)")
    print(f"{len(frames)} frames; head in slot {head_slot} from frame {head_start}; "
          f"{boss['segs']} segments, health {boss['health']}")
    print(f"chain: {checked} neighbour pairs checked, worst spacing {worst_gap:+.1f}px "
          f"(negative = overlapping)")
    print(f"health trace: {sorted({f['BossHealth'] for f in frames}, reverse=True)}; "
          f"exploded at frame {killed_at}")
    fails += check_palette(frames, spec)
    fails += check_deflect(frames, spec)
    if len(sys.argv) > 4:
        fails += visual_contiguity(log, sys.argv[4], boss)
    if spec.get("expect_boss_killed") and killed_at is None:
        fails.append("  the boss was never destroyed")
    for m in fails[:30]:
        print(m)
    if len(fails) > 30:
        print(f"  ... and {len(fails) - 30} more")
    print(f"{len(fails)} failure(s)")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
