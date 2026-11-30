#!/usr/bin/env python3
"""Check the level timeline frame by frame against a trace.

Usage: python3 tools/check_events.py level.json level.LVL probe.jsonl snapdir

Needs a trace ("probe_trace": true) from tools/mame_levelprobe.lua. Replays
the compiled level with the engine's rules (RunLevel in App.Main.s, spec in
docs/level-format.md) and checks, for every game frame:

  - distance:   LevelStep/LevelFrac advance by (LevelFrac + speed) >> 4
  - events:     SPEED / THEME / LOOP / END take effect at their distance
                (LevelEvt, ScrollSpeed, CurrentStage, LevelEvtOn match)
  - movement:   every scenery object's Z drops by exactly the speed in
                force when it moved (the previous frame's ScrollSpeed)
  - spawning:   placed objects appear at their type's horizon Z
  - theme:      palette 0 checker colours are the theme's colours, and the
                ground in each screenshot uses exactly those two colours
  - loop:       the timeline restarts and events replay

Exit status 1 on any mismatch.
"""
import json
import os
import re
import struct
import sys

from PIL import Image

SRC = os.path.join(os.path.dirname(__file__), "..", "App.Main.s")
SPEED_MIN, SPEED_MAX, NUM_STAGES = 1, 48, 5
DEPTHS = {0: 16, 1: 8, 2: 14}            # tree, rock, bush
OPS = {0: "END", 1: "SPEED", 2: "AMBIENT", 3: "PLACE", 4: "THEME", 5: "LOOP"}


def spawn_z(nature):
    return (DEPTHS[nature] - 1) * 16 + 15


def load_events(lvl_path):
    data = open(lvl_path, "rb").read()
    first = struct.unpack_from("<H", data, 8)[0]
    events, p = {}, first
    while p < len(data):
        dist, op, ln = struct.unpack_from("<HBB", data, p)
        events[p] = {"off": p, "dist": dist, "op": op, "len": ln,
                     "params": data[p + 4:p + ln]}
        p += ln
    return first, events


def load_themes():
    src = open(SRC).read()
    block = src.split("\nStageThemes\n", 1)[1]
    words = [int(v, 16) for v in re.findall(r"^\s+da\s+\$([0-9A-Fa-f]{4})", block, re.M)]
    return [words[i * 14:i * 14 + 2] for i in range(NUM_STAGES)]


def rgb(word):
    return (((word >> 8) & 15) * 17, ((word >> 4) & 15) * 17, (word & 15) * 17)


def step_sim(sim, first, events):
    """One frame of RunLevel: advance distance, fire due events."""
    total = sim["frac"] + sim["speed"]
    sim["frac"] = total & 15
    sim["step"] += total >> 4
    while sim["on"]:
        e = events.get(sim["evt"])
        if e is None or e["dist"] > sim["step"]:
            break
        if e["len"] < 4 or e["op"] == 0:
            sim["on"] = 0
            break
        if e["op"] == 5:                       # LOOP: restart, resume next frame
            sim["evt"], sim["step"], sim["frac"] = first, 0, 0
            sim["loops"] += 1
            break
        if e["op"] == 1:
            sim["speed"] = min(max(struct.unpack_from("<H", e["params"])[0], SPEED_MIN), SPEED_MAX)
        elif e["op"] == 4 and e["params"][0] < NUM_STAGES:
            sim["stage"] = e["params"][0]
        elif e["op"] == 3:
            sim["spawns"].append(e)
        sim["evt"] += e["len"]


def main():
    level_path, lvl_path, log_path, snapdir = sys.argv[1:5]
    first, events = load_events(lvl_path)
    themes = load_themes()
    lines = [json.loads(l) for l in open(log_path) if l.strip()]
    frames = [l for l in lines if l["type"] == "frame"]
    shots = [l for l in lines if l["type"] == "shot"]
    if not frames:
        sys.exit("no frame trace in the log (set \"probe_trace\": true)")
    fails = []

    def fail(n, msg):
        fails.append(f"  frame {n}: {msg}")

    # --- Timeline replay -------------------------------------------------
    f0 = frames[0]
    sim = {"step": f0["step"], "frac": f0["LevelFrac"], "speed": f0["ScrollSpeed"],
           "stage": f0["CurrentStage"], "evt": f0["LevelEvt"], "on": f0["LevelEvtOn"],
           "loops": 0, "spawns": []}
    spawn_log, loops_seen, prev = [], 0, f0
    for f in frames[1:]:
        if prev["dead"] or f["dead"]:
            # Shape_Action (and so the timeline) is frozen while dead: resync
            sim.update(step=f["step"], frac=f["LevelFrac"], speed=f["ScrollSpeed"],
                       stage=f["CurrentStage"], evt=f["LevelEvt"], on=f["LevelEvtOn"])
            prev = f
            continue
        sim["spawns"] = []
        step_sim(sim, first, events)
        if f["step"] < prev["step"]:
            loops_seen += 1
        for key, name in (("step", "step"), ("frac", "LevelFrac"), ("speed", "ScrollSpeed"),
                          ("stage", "CurrentStage"), ("evt", "LevelEvt"), ("on", "LevelEvtOn")):
            if sim[key] != f[name]:
                fail(f["n"], f"{name} is {f[name]}, timeline says {sim[key]} "
                     f"(step {prev['step']}->{f['step']})")
                sim[key] = f[name]           # resync so one slip isn't reported forever

        # --- Movement and spawning --------------------------------------
        before = {o["slot"]: o for o in prev["objs"] if o["slot"] < 8}
        after = {o["slot"]: o for o in f["objs"] if o["slot"] < 8}
        for slot, o in after.items():
            p = before.get(slot)
            if p and p["nature"] == o["nature"] and o["z"] < p["z"]:
                if o["z"] != p["z"] - prev["ScrollSpeed"]:
                    fail(f["n"], f"slot {slot} Z {p['z']}->{o['z']}, expected a drop of "
                         f"{prev['ScrollSpeed']} (speed when it moved)")
            elif o["nature"] in DEPTHS:      # new object this frame
                if o["z"] != spawn_z(o["nature"]):
                    fail(f["n"], f"slot {slot} spawned at Z {o['z']}, expected "
                         f"{spawn_z(o['nature'])} for nature {o['nature']}")
                x = o["hori"] - f["cx"]
                x = x - 0x10000 if x & 0x8000 else x
                spawn_log.append((f["n"], f["step"], o["nature"], x))
                due = [e for e in sim["spawns"]
                       if e["params"][0] == o["nature"]
                       and struct.unpack_from("<h", e["params"], 2)[0] == x]
                if not due:
                    fail(f["n"], f"slot {slot} nature {o['nature']} x={x} appeared, "
                         f"but no PLACE for it fired this frame")
        for slot, p in before.items():
            if slot not in after and p["nature"] in DEPTHS and p["z"] >= prev["ScrollSpeed"]:
                fail(f["n"], f"slot {slot} vanished at Z {p['z']} (speed {prev['ScrollSpeed']})")

        # --- Theme palette ------------------------------------------------
        want = themes[f["CurrentStage"]]
        if f["pal0"] != want:
            fail(f["n"], f"palette 0 checker colours {f['pal0']}, theme "
                 f"{f['CurrentStage']} says {want}")
        prev = f

    # --- Ground colours in screenshots -------------------------------------
    ground = []
    for s in shots:
        img = Image.open(os.path.join(snapdir, f"{s['index']:04d}.png")).convert("RGB")
        px = img.load()
        # Screen rows 184-197 (snapshot y = row + 16): always checkerboard
        # (it is 60 rows from a horizon of 130-140; row 199 is never drawn)
        seen = {px[x, y] for y in range(200, 214) for x in range(36, 200)}
        want = {rgb(c) for c in themes[s["CurrentStage"]]}
        ok = seen == want
        ground.append(f"  step {s['step']:3d} theme {s['CurrentStage']}: ground colours "
                      f"{sorted(seen)} {'match' if ok else 'expected ' + str(sorted(want))}  "
                      f"{'OK' if ok else 'FAIL'}")
        if not ok:
            fails.append("  ground colours wrong at step %d" % s["step"])

    # --- Summary -------------------------------------------------------------
    speeds = sorted({f["ScrollSpeed"] for f in frames})
    stages = sorted({f["CurrentStage"] for f in frames})
    print(f"{len(frames)} frames traced, steps {frames[0]['step']}..{max(f['step'] for f in frames)}, "
          f"speeds seen {speeds}, themes seen {stages}, loops {loops_seen}")
    print("spawns (frame, step, nature, x): " + ", ".join(str(s) for s in spawn_log))
    for g in ground:
        print(g)
    if loops_seen == 0 and any(e["op"] == 5 for e in events.values()):
        fails.append("  the level has a LOOP but the trace never looped (run longer?)")
    for msg in fails[:40]:
        print(msg)
    if len(fails) > 40:
        print(f"  ... and {len(fails) - 40} more")
    print(f"{len(fails)} failure(s)")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
