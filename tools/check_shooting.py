#!/usr/bin/env python3
"""Check player-shot outcomes from a level test run.

Usage: python3 tools/check_shooting.py level.json probe.jsonl

Every "place" event with "expect_shot": "destroyed" or "survives" is
checked against the {"type":"explode"} events tools/mame_levelprobe.lua
logged (a scenery slot turning into an explosion), matched by type, x and
timing. Exit status 1 on any mismatch, on unexplained explosions, or if a
scheduled fire press or the end of the run is missing.
"""
import json
import sys

TYPES = {"tree": 0, "rock": 1, "bush": 2}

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
    lines = [json.loads(l) for l in open(log_path) if l.strip()]
    booms = [l for l in lines if l["type"] == "explode"]
    fires = [l["step"] for l in lines if l["type"] == "fire"]
    done = next((l["step"] for l in lines if l["type"] == "done"), None)

    cases = [e for e in level["events"]
             if e.get("op") == "place" and e.get("expect_shot") in ("destroyed", "survives")]
    failures = 0
    print(f"{len(fires)} fire press(es) at steps {fires}; "
          f"{len(booms)} explosion(s); run reached step {done}")
    missing = sorted(set(level.get("probe_fire", [])) - set(fires))
    if missing:
        failures += 1
        print(f"  FAIL: fire presses never happened at steps {missing}")

    used = set()
    for c in cases:
        hit = None
        for i, b in enumerate(booms):
            x = s16((b["hori"] - b["cx"]) & 0xFFFF)
            if (i not in used and b["was"] == TYPES[c["type"]] and x == c.get("x", 0)
                    and c["dist"] <= b["step"] <= c["dist"] + 25):
                hit = b
                used.add(i)
                break
        got = "destroyed" if hit else "survives"
        ok = got == c["expect_shot"]
        failures += not ok
        where = f" at step {hit['step']} (depth {hit['depth']})" if hit else ""
        print(f"  dist {c['dist']:3d} {c['type']:4s} x={c.get('x', 0):+4d} alt={c.get('alt', 0):3d}"
              f"{' indestructible' if c.get('indestructible') else ''}  "
              f"expect {c['expect_shot']:9s} got {got}{where}  {'OK' if ok else 'FAIL'}"
              f"  ({c.get('why', '')})")
    for i, b in enumerate(booms):
        if i not in used:
            failures += 1
            print(f"  FAIL: unexpected explosion at step {b['step']}: slot {b['slot']} "
                  f"nature {b['was']} x={s16((b['hori'] - b['cx']) & 0xFFFF)}")
    last = max((c["dist"] for c in cases), default=0) + 20
    if done is None or done < last:
        failures += 1
        print(f"  FAIL: run ended at step {done}, before the last case (step {last})")
    print(f"{len(cases)} case(s), {failures} failure(s)")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
