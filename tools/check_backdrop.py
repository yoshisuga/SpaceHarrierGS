#!/usr/bin/env python3
"""Check the backdrop band (docs/backdrops.md) in MAME snapshots.

Usage: python3 tools/check_backdrop.py level.json probe.jsonl snapdir

For each snapshot, the simulator (tools/levelsim.py) says which backdrop
is showing. The 14 rows above the horizon are compared with every backdrop
the level can show (FTA's mountains and its own), scrolled to the camera:
a backdrop fits when each of its colour indices appears as one screen
colour (sky indices 0, 4 and 14 per row). The right one must fit best,
and fit at least 95%. Levels with "probe_frames" at speed 16 (one step a
frame), and nothing drawn over the band.
"""
import json
import os
import sys
from collections import Counter, defaultdict

from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import backdrop    # noqa: E402
import levelc      # noqa: E402
import levelsim    # noqa: E402

ROOT = os.path.join(os.path.dirname(__file__), "..")
BORDER_X, BORDER_Y = 32, 16
SRC = os.path.expanduser("~/Downloads/SpaceHarrierGSSource/Space.Harrier")


def load(name):
    if name == "mountains":
        return open(os.path.join(SRC, "MOUNT"), "rb").read()
    return open(os.path.join(ROOT, "build", "BACK", levelc.backdrop_file(name) + "#060000"),
                "rb").read()


def expected(data, cx):
    """Screen band (14 rows x 256 pixels) of palette indices for camera x:
    the picture (frame 1) from pixel (cx / 2) & 255 on. Built from frame 1
    only, so a wrongly shifted frame 2 (odd positions) fails."""
    pos = (cx & 0xFFFF) >> 1 & 0xFF
    f1 = backdrop.unpack(data)
    return [[f1[r][(pos + x) % backdrop.WIDTH] for x in range(256)] for r in range(14)]


def fit(img, band, top):
    px = img.load()
    seen = defaultdict(Counter)
    for r, row in enumerate(band):
        for x, i in enumerate(row):
            key = (i, r) if i in (0, 4, 14) else (i, None)
            seen[key][px[BORDER_X + 2 * x, BORDER_Y + top + r]] += 1
    agree = sum(c.most_common(1)[0][1] for c in seen.values())
    return agree / (14 * 256)


def main():
    level, log, snapdir = sys.argv[1:4]
    src = json.load(open(level))
    frames = levelsim.simulate(levelc.compile_level(src),
                               frames=src.get("probe_frames", 600) + 10)
    by_step = {}
    for f in frames:
        by_step.setdefault(f["step"], f)
    names = sorted({f["backdrop"] for f in frames} | {"mountains"})
    data = {n: load(n) for n in names}
    shots = [json.loads(l) for l in open(log) if l.strip()]
    shots = [s for s in shots if s.get("type") == "shot"]
    bad = 0
    for s in shots:
        if s["step"] not in by_step:
            continue
        want = by_step[s["step"]]["backdrop"]
        img = Image.open(os.path.join(snapdir, f"{s['index']:04d}.png")).convert("RGB")
        scores = {n: fit(img, expected(data[n], s["cx"]), s["ligne"] - 14) for n in names}
        best = max(scores, key=scores.get)
        ok = best == want and scores[want] >= 0.95
        bad += not ok
        print(f"step {s['step']:4d} cx {s['cx'] & 0xFFFF:5d} want {want:10s} " +
              "  ".join(f"{n} {v:.3f}" for n, v in scores.items()) + ("" if ok else "  FAIL"))
    print(f"{len(shots)} snapshots, {bad} backdrop failure(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
