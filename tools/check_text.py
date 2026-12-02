#!/usr/bin/env python3
"""Check level text (TEXT events, docs/text.md) in MAME snapshots.

Usage: python3 tools/check_text.py level.json probe.jsonl snapdir

For each snapshot, the simulator (tools/levelsim.py) says which messages
are on screen at that distance. Every message the level ever shows is
checked in every snapshot: where it should be, its ink pixels (from
build/FONT.BIN) must all be one colour that the cells' clear pixels
mostly don't have; where it shouldn't be, they must not. Run at speed 16
(one distance step per frame).
"""
import json
import os
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import levelc     # noqa: E402
import levelsim   # noqa: E402

BORDER_X, BORDER_Y = 32, 16     # snapshot pixel of screen (0, 0); 2 per pixel across
ROOT = os.path.join(os.path.dirname(__file__), "..")


def font():
    d = open(os.path.join(ROOT, "build", "FONT.BIN"), "rb").read()
    first, count = d[2], d[3]
    glyphs = []
    for c in range(count):
        g = d[4 + 32 * c:36 + 32 * c]
        glyphs.append([[(g[4 * r + b // 2] >> (4 if b % 2 == 0 else 0)) & 15 == 15
                        for b in range(8)] for r in range(8)])
    return first, glyphs


def pixels(msg, first, glyphs):
    """(ink, clear) screen pixel lists of a message."""
    row, col, text = msg
    ink, clear = [], []
    for i, ch in enumerate(text.upper()):
        g = glyphs[ord(ch) - first]
        for r in range(8):
            for b in range(8):
                (ink if g[r][b] else clear).append((col * 2 + 8 * i + b, row + r))
    return ink, clear


def shown(img, msg, first, glyphs):
    """True if the message's ink is drawn in one colour, distinct from the clear pixels."""
    px = img.load()
    at = lambda p: px[BORDER_X + 2 * p[0], BORDER_Y + p[1]]
    ink, clear = pixels(msg, first, glyphs)
    if not ink:
        return False
    colour = at(ink[0])
    same = sum(at(p) == colour for p in ink) / len(ink)
    leak = sum(at(p) == colour for p in clear) / max(len(clear), 1)
    return same >= 0.98 and leak < 0.5


def main():
    level, log, snapdir = sys.argv[1:4]
    src = json.load(open(level))
    frames = levelsim.simulate(levelc.compile_level(src),
                               frames=src.get("probe_frames", 600) + 10)
    by_step = {}
    for f in frames:
        by_step.setdefault(f["step"], f)
    every = {(t["row"], t["col"], t["text"]) for f in frames for t in f["text"]}
    # ...and every text event, so a dropped one is checked as absent
    for e in src.get("events", []):
        if e.get("op") == "text" and e.get("text"):
            p = levelc.text_params(e, "check")
            every.add((p[0], p[1], e["text"]))
    first, glyphs = font()
    shots = [json.loads(l) for l in open(log) if l.strip()]
    shots = [s for s in shots if s.get("type") == "shot"]
    bad = 0
    for s in shots:
        f = by_step.get(s["step"])
        if f is None:
            print(f"step {s['step']}: not simulated")
            bad += 1
            continue
        want = {(t["row"], t["col"], t["text"]) for t in f["text"]}
        img = Image.open(os.path.join(snapdir, f"{s['index']:04d}.png")).convert("RGB")
        for m in sorted(every):
            got = shown(img, m, first, glyphs)
            ok = got == (m in want)
            bad += not ok
            print(f"step {s['step']:4d} row {m[0]:3d} {m[2]!r:32s} "
                  f"{'shown' if got else 'absent':6s} (want {'shown' if m in want else 'absent'})"
                  f"{'' if ok else '  FAIL'}")
    print(f"{len(shots)} snapshots, {bad} text failure(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
