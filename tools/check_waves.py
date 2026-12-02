#!/usr/bin/env python3
"""Check wave enemies against their compiled paths, frame by frame.

Usage: python3 tools/check_waves.py level.LVL probe.jsonl

Needs a trace ("probe_trace": true). For each WAVE in the compiled level:
  - members appear one by one, exactly `interval` frames apart
  - every frame, each member's x (relative to the camera), altitude and Z
    equal the path sample for its frame, with the member's x offset and
    mirroring applied
  - a member without a loop disappears after the path's last frame
  - every enemy bullet spawns in a frame where a member is on a fire frame
Exit status 1 on any mismatch.
"""
import json
import struct
import sys

ENEMY_SLOTS = range(8, 16)
EBULLET_SLOTS = range(20, 28)          # NUM_EBULLET_SLOTS = 8
EBULLET = 0x86
EXPLO = 0x82


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


def load(lvl):
    data = open(lvl, "rb").read()
    first, ptab = struct.unpack_from("<HH", data, 8)
    paths = []
    if ptab:
        for i in range(struct.unpack_from("<H", data, ptab)[0]):
            po = struct.unpack_from("<H", data, ptab + 2 + 2 * i)[0]
            n, loop = struct.unpack_from("<HH", data, po)
            frames = [struct.unpack_from("<bBBB", data, po + 4 + 4 * f) for f in range(n)]
            paths.append({"n": n, "loop": loop, "frames": frames})
    waves, p = [], first
    while p < len(data):
        dist, op, ln = struct.unpack_from("<HBB", data, p)
        if op == 6:
            t, path, count, interval, dx, flags, x = struct.unpack_from("<BBBBbBh", data, p + 4)
            members = [dict(x=x + i * dx, alt=0, delay=i * interval,
                            mirror=bool(flags & 1) or (bool(flags & 2) and i % 2 == 1))
                       for i in range(count)]
            waves.append(dict(dist=dist, type=t, path=path, count=count, members=members,
                              desc=f"interval {interval}, x {x}{dx:+d}/member"))
        elif op == 7:                      # formation: per-member records
            t, path, count = struct.unpack_from("<BBB", data, p + 4)
            members = []
            for i in range(count):
                mx, malt, delay, mir, _ = struct.unpack_from("<hbBBB", data, p + 8 + 6 * i)
                members.append(dict(x=mx, alt=malt, delay=delay, mirror=bool(mir)))
            waves.append(dict(dist=dist, type=t, path=path, count=count, members=members,
                              desc="formation " + ", ".join(
                                  f"({m['x']},{m['alt']:+d},d{m['delay']})" for m in members)))
        p += ln
    return paths, waves


def main():
    lvl, log = sys.argv[1:3]
    # optional: level JSON as 3rd argument, for "expect_bullets_in_flight"
    expect_flight = None
    if len(sys.argv) > 3:
        expect_flight = json.load(open(sys.argv[3])).get("expect_bullets_in_flight")
    paths, waves = load(lvl)
    frames = [json.loads(l) for l in open(log) if '"type":"frame"' in l]
    # once the player is hit the game freezes enemies for the death
    # sequence: only compare paths up to the hit
    hit = next((json.loads(l) for l in open(log) if '"type":"hit"' in l), None)
    if hit:
        frames = [f for f in frames if f["step"] < hit["step"]]
    if not frames:
        sys.exit("no frame trace in the log (set \"probe_trace\": true)")
    fails = []

    # Instances: a slot's visible run of consecutive frames
    inst, open_ = [], {}
    for f in frames:
        allvis = {o["slot"]: o for o in f["objs"]
                  if o["slot"] in ENEMY_SLOTS and o["depth"] < 16}
        vis = {k: o for k, o in allvis.items() if o["nature"] != EXPLO}
        for slot in list(open_):
            if slot not in vis or vis[slot]["nature"] != open_[slot]["nature"]:
                m = open_.pop(slot)
                # shot down: the slot turned into an explosion
                m["killed"] = slot in allvis and allvis[slot]["nature"] == EXPLO
                inst.append(m)
        for slot, o in vis.items():
            if slot not in open_:
                open_[slot] = {"slot": slot, "nature": o["nature"], "start": f["n"],
                               "samples": []}
            open_[slot]["samples"].append((f, o))
    inst += open_.values()
    inst.sort(key=lambda i: (i["start"], i["slot"]))   # same-frame members: slot order = record order
    ended_in_trace = {id(i) for i in inst if i not in open_.values()}

    print(f"{len(frames)} frames traced; {len(inst)} enemy appearance(s); "
          f"{len(waves)} wave(s) in the level")
    # A looping level replays its waves: keep matching groups of appearances
    # to the waves, in order, until every appearance is accounted for.
    k = 0
    seq = list(waves)
    while waves and k + sum(w["count"] for w in seq) <= len(inst) and len(seq) < 50 * len(waves):
        seq += waves
    for w in seq:
        if k >= len(inst):
            break
        path = paths[w["path"]]
        members = inst[k:k + w["count"]]
        k += w["count"]
        for m in members:
            m["wave"] = w
        print(f"wave @ dist {w['dist']}: {w['count']} x nature {w['type']:#x}, path {w['path']} "
              f"({path['n']} frames), {w['desc']}")
        # members appear in start order; match spec members sorted by delay
        spec = sorted(w["members"], key=lambda m: m["delay"])
        if len(members) < w["count"]:
            fails.append(f"  only {len(members)} of {w['count']} members appeared")
        for i, m in enumerate(members):
            gap = "" if i == 0 else f", {m['start'] - members[i - 1]['start']} frames after previous"
            ms = spec[i]
            mirror = ms["mirror"]
            bad = 0
            for kf, (f, o) in enumerate(m["samples"]):
                idx = kf
                if idx >= path["n"]:
                    if path["loop"] == 0xFFFF:
                        bad += 1
                        fails.append(f"  member {i}: still visible after its last path frame")
                        break
                    idx = path["loop"] + (idx - path["n"]) % (path["n"] - path["loop"])
                sx, salt, sz, _ = path["frames"][idx]
                want_x = (-sx if mirror else sx) + ms["x"]
                want_alt = min(max(salt + ms["alt"], 0), 255)
                got_x = s16((o["hori"] - f["cx"]) & 0xFFFF)
                if (got_x, o["alt"], o["z"], o["depth"]) != (want_x, want_alt, sz, sz >> 4):
                    bad += 1
                    if bad <= 3:
                        fails.append(f"  member {i} path frame {kf}: x/alt/z/depth "
                                     f"{(got_x, o['alt'], o['z'], o['depth'])}, path says "
                                     f"{(want_x, want_alt, sz, sz >> 4)}")
            if i and m["start"] - members[0]["start"] != ms["delay"] - spec[0]["delay"]:
                fails.append(f"  member {i} started {m['start'] - members[0]['start']} frames "
                             f"after the first, expected {ms['delay'] - spec[0]['delay']}")
            if (path["loop"] == 0xFFFF and id(m) in ended_in_trace and not m.get("killed")
                    and len(m["samples"]) != path["n"]):
                fails.append(f"  member {i} visible for {len(m['samples'])} frames, "
                             f"path has {path['n']}")
            print(f"  member {i}: slot {m['slot']}, frame {m['start']}{gap}, "
                  f"{len(m['samples'])} frames on path{', mirrored' if mirror else ''}"
                  f"{', SHOT DOWN' if m.get('killed') else ''}, "
                  f"{'all samples match' if not bad else f'{bad} mismatch(es)'}")

    # Enemy bullets: each must start on a frame where a member is at a fire frame
    shooters = {}
    for m in inst:
        if "wave" not in m:
            continue
        path = paths[m["wave"]["path"]]
        for kf, (f, o) in enumerate(m["samples"]):
            if kf < path["n"] and path["frames"][kf][3] & 1:   # its own path's fire frames
                shooters.setdefault(f["n"], []).append(m["slot"])
    prev, spawned = set(), []
    for f in frames:
        now = {o["slot"] for o in f["objs"] if o["slot"] in EBULLET_SLOTS
               and o["nature"] == EBULLET and o["depth"] < 16}
        for slot in now - prev:
            spawned.append(f["n"])
            if f["n"] not in shooters:
                fails.append(f"  enemy bullet appeared in frame {f['n']} (slot {slot}) "
                             f"with no enemy on a fire frame")
        prev = now
    # most enemy bullets visible at once
    in_flight = max((sum(1 for o in f["objs"] if o["slot"] in EBULLET_SLOTS and
                         o["nature"] == EBULLET and o["depth"] < 16) for f in frames), default=0)
    print(f"enemy bullets in flight at once: up to {in_flight}")
    if expect_flight is not None and in_flight != expect_flight:
        fails.append(f"  expected {expect_flight} enemy bullets in flight at once, saw {in_flight}")
    kills = sum(1 for m in inst if m.get("killed"))
    print(f"enemies shot down: {kills}")
    if len(sys.argv) > 3:
        spec = json.load(open(sys.argv[3]))
        need = spec.get("expect_enemy_kills")
        if need is not None and kills < need:
            fails.append(f"  expected at least {need} enemy kill(s), got {kills}")
        # "expect_no_kills_before_step": shots before then must be stopped
        # (e.g. a path "shield")
        before = spec.get("expect_no_kills_before_step")
        if before is not None:
            for m in inst:
                if m.get("killed"):
                    step = m["samples"][-1][0]["step"] + 1
                    print(f"  kill: slot {m['slot']} at step {step}")
                    if step < before:
                        fails.append(f"  slot {m['slot']} was shot down at step {step}, "
                                     f"before step {before} (it should be shielded)")
    if len(sys.argv) > 3:
        # "expect_player_hit": true/false (needs "probe_invincible" off)
        hit_want = json.load(open(sys.argv[3])).get("expect_player_hit")
        hits = [json.loads(l) for l in open(sys.argv[2]) if '"type":"hit"' in l]
        if hits:
            h = hits[0]
            near = [f"slot {o['slot']} nature 0x{o['nature']:02X} z {o['z']}"
                    for o in h["objs"] if 8 <= o["slot"] < 16 and o["z"] < 16]
            print(f"player hit at step {h['step']} (depth-0 enemies: {', '.join(near) or 'none'})")
        else:
            print("player not hit")
        if hit_want is True and not hits:
            fails.append("  expected the player to be hit")
        if hit_want is False and hits:
            fails.append(f"  player was hit at step {hits[0]['step']}, expected no hit")
    want = sum(1 for n in shooters for _ in shooters[n])
    print(f"enemy bullets: {len(spawned)} spawned at frames {spawned}; "
          f"{want} fire frame(s) reached (8 bullet slots max)")
    if want and not spawned:
        fails.append("  fire frames were reached but no enemy bullet appeared")
    for msg in fails[:30]:
        print(msg)
    print(f"{len(fails)} failure(s)")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
