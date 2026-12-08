#!/usr/bin/env python3
"""Check level text (TEXT events, docs/text.md) in MAME snapshots.

Usage: python3 tools/check_text.py level.json probe.jsonl snapdir

For each snapshot, the simulator (tools/levelsim.py) says which messages
are on screen at that distance. Every message the level ever shows is
checked in every snapshot: where it should be, its ink pixels (from
build/FONT.BIN) must all be one colour that the cells' clear pixels
mostly don't have; where it shouldn't be, they must not. Title-font
messages ("font": "title", build/TITLE.BIN) are checked pixel by pixel:
each of the glyphs' coloured pixels must show its palette colour
(tools/font.py PALETTE). Run at speed 16 (one distance step per frame).
"""
import json
import os
import sys

from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
import font as fontpy   # noqa: E402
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


def title_font():
    """{glyph index: [(dx, dy, colour index)]} from build/TITLE.BIN."""
    d = open(os.path.join(ROOT, "build", "TITLE.BIN"), "rb").read()
    first, count, wb, h = d[2], d[3], d[4], d[5]
    out = {}
    for c in range(count):
        off = int.from_bytes(d[6 + 2 * c:8 + 2 * c], "little")
        px = []
        if off:
            for r in range(h):
                for wd in range(wb // 2):
                    p = off + (r * (wb // 2) + wd) * 4
                    for k, b in enumerate(d[p + 2:p + 4]):
                        for n, v in enumerate((b >> 4, b & 15)):
                            if v:
                                px.append((wd * 4 + k * 2 + n, r, v))
        out[c] = px
    return first, out


def title_shown(img, msg, tfirst, tglyphs):
    """True if at least 95% of the message's coloured pixels show their colour."""
    row, col, text, _ = msg
    px = img.load()
    want = []
    for i, ch in enumerate(text.upper()):
        for dx, dy, v in tglyphs.get(ord(ch) - tfirst, []):
            want.append(((col + fontpy.TITLE_ADV * i) * 2 + dx, row + dy, v))
    if not want:
        return False
    hit = sum(px[BORDER_X + 2 * x, BORDER_Y + y] == fontpy.PALETTE[v] for x, y, v in want)
    return hit / len(want) >= 0.95


def pixels(msg, first, glyphs):
    """(ink, clear) screen pixel lists of a message."""
    row, col, text, _ = msg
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
    every = {(t["row"], t["col"], t["text"], t["font"]) for f in frames for t in f["text"]}
    # ...and every text event, so a dropped one is checked as absent
    for e in src.get("events", []):
        if e.get("op") == "text" and e.get("text"):
            p = levelc.text_params(e, "check")
            every.add((p[0], p[1], e["text"], e.get("font", "small")))
    first, glyphs = font()
    tfirst, tglyphs = title_font() if any(m[3] == "title" for m in every) else (0, {})
    shots = [json.loads(l) for l in open(log) if l.strip()]
    shots = [s for s in shots if s.get("type") == "shot"]
    bad = 0
    for s in shots:
        f = by_step.get(s["step"])
        if f is None:
            print(f"step {s['step']}: not simulated")
            bad += 1
            continue
        want = {(t["row"], t["col"], t["text"], t["font"]) for t in f["text"]}
        img = Image.open(os.path.join(snapdir, f"{s['index']:04d}.png")).convert("RGB")
        for m in sorted(every):
            got = (title_shown(img, m, tfirst, tglyphs) if m[3] == "title"
                   else shown(img, m, first, glyphs))
            ok = got == (m in want)
            bad += not ok
            print(f"step {s['step']:4d} row {m[0]:3d} {m[2]!r:32s} "
                  f"{'shown' if got else 'absent':6s} (want {'shown' if m in want else 'absent'})"
                  f"{'' if ok else '  FAIL'}")
    print(f"{len(shots)} snapshots, {bad} text failure(s)")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
