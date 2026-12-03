#!/usr/bin/env python3
"""Check MAME snapshots for ghosts: pixels left behind by a sprite that
moved (docs/graphics-engine.md, "Still ground").

Usage: python3 tools/check_ghost.py probe.jsonl snapdir

For a level with no objects, the camera and the horizon still and only
the Harrier moving (levels/test_ghost.json). Then any two snapshots show
the same picture outside both Harrier boxes, up to palette changes per
row (the checkerboard's colour cycling). So within each row, the colours
of one snapshot must map one-to-one onto the other's. A ghost (the
Harrier still showing where it was) breaks that: the same background
colour then sits beside Harrier colours. A ghost that stays put shows in
every snapshot alike, so each snapshot is also checked on its own: outside
the Harrier box, a sky row has one colour and a checkerboard row two.
"""
import json
import os
import sys

from PIL import Image

BORDER_X, BORDER_Y = 32, 16     # snapshot pixel of screen (0, 0); 2 per pixel across
PLAY_W = 256                    # play area width (screen pixels)
TOP = 16                        # skip the FPS readout's rows
HW, HH = 16 * 2, 48             # Harrier: 16 bytes (32 pixels) x 48 rows


def main():
    log, snapdir = sys.argv[1], sys.argv[2]
    shots = [json.loads(l) for l in open(log)]
    shots = [s for s in shots if s.get("type") == "shot"]
    if len(shots) < 2:
        print("need two snapshots or more")
        return 1
    frames = []
    for s in shots:
        if s["cx"] != shots[0]["cx"] or s["ligne"] != shots[0]["ligne"] or s["objs"]:
            print(f"step {s['step']}: camera, horizon or objects differ; not a ghost test")
            return 1
        img = Image.open(os.path.join(snapdir, f"{s['index']:04d}.png")).convert("RGB")
        px = img.load()
        box = (s["hcol"] * 2, s["hrow"], s["hcol"] * 2 + HW, s["hrow"] + HH)
        frames.append((s["step"], px, box))
    fails = 0
    ligne = shots[0]["ligne"]
    for si, pi, bi in frames:
        bad = []
        for y in list(range(TOP, ligne - 14)) + list(range(ligne, 200)):
            cols = {pi[BORDER_X + 2 * x, BORDER_Y + y] for x in range(PLAY_W)
                    if not (bi[0] <= x < bi[2] and bi[1] <= y < bi[3])}
            if len(cols) > (1 if y < ligne else 2):
                bad.append(y)
        if bad:
            fails += 1
            print(f"step {si}: rows {bad[0]}-{bad[-1]} have extra colours outside the "
                  f"Harrier box ({len(bad)} rows): a ghost  FAIL")
    for i, (si, pi, bi) in enumerate(frames):
        for sj, pj, bj in frames[i + 1:]:
            bad = []
            for y in range(TOP, 200):
                fwd, back = {}, {}
                clash = False
                for x in range(PLAY_W):
                    if any(b[0] <= x < b[2] and b[1] <= y < b[3] for b in (bi, bj)):
                        continue
                    a = pi[BORDER_X + 2 * x, BORDER_Y + y]
                    b = pj[BORDER_X + 2 * x, BORDER_Y + y]
                    if fwd.setdefault(a, b) != b or back.setdefault(b, a) != a:
                        clash = True
                        break
                if clash:
                    bad.append(y)
            if bad:
                fails += 1
                print(f"steps {si} / {sj}: rows {bad[0]}-{bad[-1]} differ outside both "
                      f"Harrier boxes ({len(bad)} rows): a ghost  FAIL")
    print(f"{len(frames)} snapshots, {len(frames) * (len(frames) - 1) // 2} pairs, "
          f"{fails} failure(s)")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
