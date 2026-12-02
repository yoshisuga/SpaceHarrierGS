#!/usr/bin/env python3
"""Check ambient (random) scenery against the level's AMBIENT settings.

Usage: python3 tools/check_ambient.py level.json probe.jsonl

Needs a trace ("probe_trace": true). Finds every spawn (an object appearing
at its type's horizon Z) and checks it against the AMBIENT event in force
at that step:
  - type is in the mix; altitude within the entry's range (0 if none)
  - x within -spread..+spread; spawned at the horizon Z for its type
  - nothing spawns while density is 0
  - at most 8 - AMB_RESERVE (= 6) scenery objects active at once
  - per-type proportions match the weights (statistical tolerance)
  - x is centre-weighted (average of two rolls)
Exit status 1 on any failure.
"""
import json
import math
import sys

TYPES = {"tree": 0, "rock": 1, "bush": 2}
NAMES = {v: k for k, v in TYPES.items()}
DEPTHS = {0: 16, 1: 8, 2: 14}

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
AMB_RESERVE = 2


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


def main():
    level_path, log_path = sys.argv[1:3]
    level = json.load(open(level_path))
    use_level_scenery(level)
    ambients = sorted((e for e in level["events"] if e.get("op") == "ambient"),
                      key=lambda e: e["dist"])
    frames = [json.loads(l) for l in open(log_path) if '"type":"frame"' in l]
    if not frames:
        sys.exit("no frame trace in the log (set \"probe_trace\": true)")

    def settings_at(step):
        cur = None
        for e in ambients:
            if e["dist"] <= step:
                cur = e
        return cur

    fails, spawns, max_active = [], [], 0
    prev = frames[0]
    for f in frames[1:]:
        scen = [o for o in f["objs"] if o["slot"] < 8 and o["nature"] in DEPTHS]
        max_active = max(max_active, len([o for o in f["objs"] if o["slot"] < 8]))
        before = {o["slot"]: o for o in prev["objs"] if o["slot"] < 8}
        for o in scen:
            p = before.get(o["slot"])
            if p and p["nature"] == o["nature"] and o["z"] < p["z"]:
                continue                      # existing object moving
            amb = settings_at(f["step"])
            x = s16((o["hori"] - f["cx"]) & 0xFFFF)
            spawns.append({"frame": f["n"], "step": f["step"], "nature": o["nature"],
                           "x": x, "alt": o["alt"], "z": o["z"], "amb": amb})
            where = f"frame {f['n']} step {f['step']}: {NAMES[o['nature']]} x={x} alt={o['alt']}"
            if amb is None or not amb.get("density"):
                fails.append(f"  {where}: spawned while ambient density is 0")
                continue
            mix = {TYPES[m["type"]]: m for m in amb["mix"]}
            if o["nature"] not in mix:
                fails.append(f"  {where}: type not in the mix {list(mix)}")
                continue
            lo, hi = mix[o["nature"]].get("alt", [0, 0])
            if not lo <= o["alt"] <= hi:
                fails.append(f"  {where}: altitude outside {lo}..{hi}")
            spread = min(amb.get("spread", 64), 127)
            if not -spread <= x <= spread:
                fails.append(f"  {where}: x outside -{spread}..{spread}")
            want_z = (DEPTHS[o["nature"]] - 1) * 16 + 15
            if o["z"] != want_z:
                fails.append(f"  {where}: spawned at Z {o['z']}, expected {want_z}")
        prev = f
    if max_active > 8 - AMB_RESERVE:
        fails.append(f"  {max_active} scenery objects active at once; ambient should "
                     f"leave {AMB_RESERVE} of 8 slots free")

    # Statistics per AMBIENT event
    print(f"{len(frames)} frames, steps {frames[0]['step']}..{frames[-1]['step']}, "
          f"{len(spawns)} spawns, at most {max_active} scenery objects active")
    for amb in ambients:
        mine = [s for s in spawns if s["amb"] is amb]
        print(f"ambient @ dist {amb['dist']}: density {amb.get('density', 16)}, "
              f"spread {amb.get('spread', 64)} -> {len(mine)} spawns")
        if not amb.get("density") or not mine:
            continue
        total = sum(m.get("weight", 1) for m in amb["mix"])
        for m in amb["mix"]:
            n = sum(1 for s in mine if s["nature"] == TYPES[m["type"]])
            p = m.get("weight", 1) / total
            tol = 3 * math.sqrt(p * (1 - p) / len(mine)) + 0.05
            ok = abs(n / len(mine) - p) <= tol
            print(f"  {m['type']:4s}: {n:3d} ({n / len(mine):.0%}), weight share {p:.0%} "
                  f"(+/-{tol:.0%})  {'OK' if ok else 'FAIL'}")
            if not ok:
                fails.append(f"  {m['type']} share {n / len(mine):.0%} vs {p:.0%}")
        xs = [s["x"] for s in mine]
        spread = min(amb.get("spread", 64), 127)
        mean = sum(xs) / len(xs)
        inner = sum(1 for x in xs if abs(x) <= spread / 2) / len(xs)
        alts = [s["alt"] for s in mine if s["nature"] == 1]
        print(f"  x: min {min(xs)}, max {max(xs)}, mean {mean:+.1f}, "
              f"{inner:.0%} within +/-{spread // 2} (centre-weighted: expect ~75%)"
              + (f"; rock alt {min(alts)}..{max(alts)}" if alts else ""))
        if len(xs) >= 20 and (abs(mean) > spread / 3 or inner < 0.55):
            fails.append(f"  x distribution not centre-weighted: mean {mean:+.1f}, "
                         f"{inner:.0%} within half spread")
    for msg in fails[:40]:
        print(msg)
    print(f"{len(fails)} failure(s)")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
