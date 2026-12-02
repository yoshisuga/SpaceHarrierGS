#!/usr/bin/env python3
"""Check player-collision outcomes from a level test run.

Usage: python3 tools/check_collisions.py level.json probe.jsonl

Every "place" event with "expect": "hit" or "miss" is checked against the
hits tools/mame_levelprobe.lua logged. A hit is attributed to the solid
scenery object that was at the player's plane (Z below one frame of
movement) in the frame the player died, matched by type, x and timing.
Exit status 1 on any mismatch, on unattributed hits, or if the run
stopped before every expected object had reached the player.
"""
import json
import sys

TYPES = {"tree": 0, "rock": 1, "bush": 2}
SOLID = {0, 1}                  # natures with OF_SOLID (see ObjFlags)
DEPTHS = {0: 16, 1: 8, 2: 14}   # spawn depth = depths - 1

sys.path.insert(0, __import__("os").path.dirname(__import__("os").path.abspath(__file__)))
import levelc  # noqa: E402


def use_level_scenery(level):
    """Point TYPES/DEPTHS at the level's scenery set (default: tree, rock, bush)."""
    nat, depths = levelc.scenery_types(level)
    TYPES.clear(); TYPES.update(nat)
    if "DEPTHS" in globals():
        DEPTHS.clear(); DEPTHS.update(depths)
    if "NAMES" in globals():
        NAMES.clear(); NAMES.update({v: k for k, v in nat.items()})


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


def main():
    level_path, log_path = sys.argv[1:3]
    level = json.load(open(level_path))
    use_level_scenery(level)
    speed = level.get("speed", 16)
    window = max(16, speed)
    lines = [json.loads(l) for l in open(log_path) if l.strip()]
    hits = [l for l in lines if l["type"] == "hit"]
    done = next((l["step"] for l in lines if l["type"] == "done"), None)

    cases = [e for e in level["events"]
             if e.get("op") == "place" and e.get("expect") in ("hit", "miss")]
    for c in cases:
        c["_hits"] = []

    unattributed = []
    for h in hits:
        culprits = [o for o in h["objs"]
                    if o["nature"] in SOLID and o["z"] < window and o["slot"] < 8]
        matched = False
        for o in culprits:
            x = s16((o["hori"] - h["cx"]) & 0xFFFF)
            for c in cases:
                if TYPES[c["type"]] != o["nature"] or c.get("x", 0) != x:
                    continue
                # object reaches the player DEPTHS-1 steps after spawning
                arrive = c["dist"] + DEPTHS[o["nature"]] - 1
                if abs(h["step"] - arrive) <= 2:
                    c["_hits"].append(h)
                    matched = True
        if not matched:
            unattributed.append(h)

    failures = 0
    print(f"{len(hits)} player hit(s) logged; run reached step {done}")
    for c in cases:
        got = "hit" if c["_hits"] else "miss"
        ok = got == c["expect"]
        failures += not ok
        where = f" at step {c['_hits'][0]['step']} (Harrier row {c['_hits'][0]['hrow']})" \
            if c["_hits"] else ""
        print(f"  dist {c['dist']:3d} {c['type']:4s} x={c.get('x', 0):+4d} "
              f"alt={c.get('alt', 0):3d}  expect {c['expect']:4s} got {got}{where}  "
              f"{'OK' if ok else 'FAIL'}  ({c.get('why', '')})")
    for h in unattributed:
        failures += 1
        print(f"  FAIL: hit at step {h['step']} not caused by any expected object: "
              f"{[(o['nature'], s16((o['hori'] - h['cx']) & 0xFFFF), o['z']) for o in h['objs']]}")
    last = max(c["dist"] + DEPTHS[TYPES[c["type"]]] for c in cases) if cases else 0
    if done is None or done < last:
        failures += 1
        print(f"  FAIL: run ended at step {done}, before the last case (step {last})")
    print(f"{len(cases)} case(s), {failures} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
