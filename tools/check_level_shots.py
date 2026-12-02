#!/usr/bin/env python3
"""Check level-test snapshots: is every object drawn where it should be?

Usage: python3 tools/check_level_shots.py probe.jsonl snapdir outdir

For each snapshot logged by tools/mame_levelprobe.lua, this recomputes each
scenery object's screen box with the same projection as Print_Shape
(App.Main.s), detects the pixels actually drawn near it, and compares them.
Writes annotated images (red = expected box, cyan = detected pixels),
a contact sheet, and report.txt to outdir. Exit status 1 if anything fails.

Snapshot geometry (MAME apple2gs, 320 mode): screen pixel (x, y) is at
snapshot (BORDER_X + 2x, BORDER_Y + y). Checked each shot against the
Harrier sprite (drawn at HarrierCol/HarrierRow, 16 bytes x 48 rows).
"""
import json
import os
import re
import sys

from PIL import Image, ImageDraw

BORDER_X, BORDER_Y = 32, 16
PLAY_BYTES = 128                      # 256 pixels of play area per row
TOL = 2                               # snapshot pixels of tolerance
SRC = os.path.join(os.path.dirname(__file__), "..", "App.Main.s")

# Enemy and scenery slot natures -> ShapeInfo index. Their sprites come
# from the sets the level loaded (sprites/*.json): base, depths, animation
# frames and flags are read from the engine's tables (the probe's "eslots"
# record), widths and heights from Shape_Largeur / Shape_Hauteur.
ESLOT_NATURES = {0x83: 5, 0x84: 6, 0x85: 7, 0x8A: 12}
SSLOT_NATURES = {0x00: 0, 0x01: 1, 0x02: 2, 0x8B: 13}
OF_FLY = 0x10
SLOTS = {}              # nature -> dict(base, depths, anim, flags), set in main
SIZES = {}              # "largeur"/"hauteur": per shape number
# Objects drawn but not checked: their boxes are only excluded from other
# objects' measurements (bullets and explosions next to ships, trees...)
AUX = {0x81: ("shot", 51, 11, "Tbl_Tir"),
       0x82: ("explosion", 40, 11, "Tbl_Explo"),
       0x86: ("ebullet", 209, 45, "Tbl_Fire")}   # spun shot: depths 0-5 x 6, then 6-14


def load_source_tables():
    src = open(SRC).read()
    m = re.search(r"^Decalage_Y\s+dfb\s+([\d,\s]+)", src, re.M)
    decal = [int(v) for v in m.group(1).replace(" ", "").split(",") if v]
    frames = {}
    for _, (_, _, n, label) in AUX.items():
        block = src.split("\n" + label + "\n", 1)[1]
        rows = re.findall(r"^\s+da\s+([$\w]+),\s*([$\w]+),\s*([$\w]+)", block, re.M)[:n]
        conv = lambda v: int(v[1:], 16) if v.startswith("$") else int(v)
        frames[label] = [(conv(a), conv(b), conv(c)) for a, b, c in rows]
    return decal, frames


def s16(v):
    return v - 0x10000 if v & 0x8000 else v


def scale4(obj, decal):
    """Print_Shape's perspective factor x4: enemy slots (8-15) whose z
    agrees with their depth are smooth between depths (DecZ4), the rest
    use the whole depth."""
    d, z, slot = obj["depth"], obj.get("z"), obj.get("slot", 0)
    if z is not None and 8 <= slot < 16 and z >> 4 == d:
        a = decal[min(d, 15)]
        b = decal[d + 1] if d < 15 else a
        return int(4 * (a + (b - a) * (z & 15) / 16) + 0.5)
    return 4 * decal[d]


def animated(o):
    """An enemy drawn with its animation frames (depth 0, or open)."""
    s = SLOTS.get(o["nature"])
    # per-depth poses (pd) are all the size of their depth: checked as usual
    return bool(s and s["anim"] and not s.get("pd") and (o["depth"] == 0 or o.get("open")))


def checked(n):
    return n in SLOTS


def expected_box(obj, shot, decal, frames, hauteur):
    """Mirror of Print_Shape. Returns dict or None if the engine skips it."""
    depth = obj["depth"]
    s = SLOTS[obj["nature"]]
    name, fly = s["name"], s["flags"] & OF_FLY
    d, pd = min(depth, s["depths"] - 1), s.get("pd", 0)
    if pd:      # 4 poses at each of the pd nearest depths, then still frames
        shape = s["base"] + (4 * d if d < pd else 3 * pd + d)
    else:
        shape = s["base"] + s["anim"] + d
    nlgn, ncol = SIZES["hauteur"][shape], SIZES["largeur"][shape]
    d4 = scale4(obj, decal)
    delta = s16((obj["hori"] - shot["cx"]) & 0xFFFF)
    proj = min(abs(delta), 255) * d4 >> 6
    # x is the object's centre: left edge = projected point - width/2
    col = (-proj if delta < 0 else proj) + 0x40 - (ncol >> 1)
    if not (col >= -32 and col < 0x80):
        return None
    alt = obj["alt"] & 0xFF
    ascale = max(d4, 48) if fly else d4
    altoff = (alt * ascale) >> 7 if alt else 0
    row = (shot["ligne"] + (d4 >> 2) - hauteur[shape] - altoff) & 0xFF
    if row >= 200:
        return None
    return {"name": name, "shape": shape, "col": col, "row": row,
            "w": ncol, "h": nlgn, "hauteur": hauteur[shape]}


def aux_box(obj, shot, decal, frames, hauteur):
    """Approximate screen box of a bullet/explosion (exclusion only)."""
    depth = obj["depth"]
    if obj["nature"] in SLOTS:           # animated enemy: its largest frame
        shape = SLOTS[obj["nature"]]["base"]
        nlgn, ncol = SIZES["hauteur"][shape], SIZES["largeur"][shape]
    else:
        name, base, n, label = AUX[obj["nature"]]
        if obj["nature"] == 0x86:            # enemy bullet: rotation frames at depth 0
            d = min(depth, 14)
            idx = d * 6 if d < 6 else 36 + (d - 6)       # spin frames share one box size
        else:
            idx = min(depth, n - 1)
        shape = base + idx
        _, nlgn, ncol = frames[label][idx]
    d4 = scale4(obj, decal)
    delta = s16((obj["hori"] - shot["cx"]) & 0xFFFF)
    proj = min(abs(delta), 255) * d4 >> 6
    col = (-proj if delta < 0 else proj) + 0x40 - (ncol >> 1)
    alt = obj["alt"] & 0xFF
    row = (shot["ligne"] + (d4 >> 2) - hauteur[shape] - ((alt * d4) >> 7)) & 0xFF
    if row >= 200:
        return None
    b = to_snap(col, row, max(ncol, 16), max(nlgn, 16))   # generous: rotations vary
    return [b[0] - 8, b[1] - 8, b[2] + 8, b[3] + 8]


def to_snap(col, row, wbytes, h):
    x0 = BORDER_X + 4 * col
    y0 = BORDER_Y + row
    return [x0, y0, x0 + 4 * wbytes, y0 + h]


def clip(box):
    x0, y0, x1, y1 = box
    return [max(x0, BORDER_X), max(y0, BORDER_Y),
            min(x1, BORDER_X + 4 * PLAY_BYTES), min(y1, BORDER_Y + 200)]


def static_background(images):
    """Per-pixel most common colour across shots. Sky and mountains only
    depend on camera x and horizon, so this recovers them under objects
    (which move between shots)."""
    from collections import Counter
    pxs = [im.load() for im in images]
    w, h = images[0].size
    mode = {}
    for y in range(BORDER_Y, BORDER_Y + 200):
        for x in range(BORDER_X, BORDER_X + 4 * PLAY_BYTES):
            c, k = Counter(p[x, y] for p in pxs).most_common(1)[0]
            if k * 2 > len(pxs):
                mode[x, y] = c
    return mode


def background(img, boxes):
    """Per-row background colours: common colours outside all object boxes.
    (Ground rows: the two checker colours, which change with scroll phase.)"""
    px = img.load()
    bg = {}
    for y in range(BORDER_Y, BORDER_Y + 200):
        counts, n = {}, 0
        for x in range(BORDER_X, BORDER_X + 4 * PLAY_BYTES):
            if any(b[0] <= x < b[2] and b[1] <= y < b[3] for b in boxes):
                continue
            c = px[x, y]
            counts[c] = counts.get(c, 0) + 1
            n += 1
        bg[y] = {c for c, k in counts.items() if n and k >= 0.04 * n}
    return bg


def detect(img, bg, window, exclude, static):
    px = img.load()
    x0, y0, x1, y1 = clip(window)
    xs, ys, n = [], [], 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            if any(b[0] <= x < b[2] and b[1] <= y < b[3] for b in exclude):
                continue
            c = px[x, y]
            if c not in bg[y] and static.get((x, y)) != c:
                xs.append(x); ys.append(y); n += 1
    if n < 4:
        return None
    return [min(xs), min(ys), max(xs) + 1, max(ys) + 1, n]


def overlap(a, b):
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


def visible_fraction(box, covers):
    """Fraction of box pixels not inside any of the covering boxes."""
    x0, y0, x1, y1 = box
    total = max(0, x1 - x0) * max(0, y1 - y0)
    if not total:
        return 0.0
    free = 0
    for y in range(y0, y1):
        for x in range(x0, x1):
            if not any(c[0] <= x < c[2] and c[1] <= y < c[3] for c in covers):
                free += 1
    return free / total


def main():
    log, snapdir, outdir = sys.argv[1:4]
    os.makedirs(outdir, exist_ok=True)
    for old in os.listdir(outdir):       # stale images from earlier runs
        if old.startswith("shot_") and old.endswith(".png"):
            os.remove(os.path.join(outdir, old))
    decal, frames = load_source_tables()
    lines = [json.loads(l) for l in open(log) if l.strip()]
    es = next((l for l in lines if l["type"] == "eslots"), None)
    if es is None:
        sys.exit("no eslots record in the probe log (level never started?)")
    hauteur = es["hauteur"]
    SIZES.update(largeur=es["largeur"], hauteur=es["hauteur"])
    si = es["shapeinfo"]
    for prefix, natures in (("es", ESLOT_NATURES), ("ss", SSLOT_NATURES)):
        for nat, idx in natures.items():
            base, md, speed = si[idx * 3:idx * 3 + 3]
            if base != 40:               # 40 = explosion fallback: slot empty
                SLOTS[nat] = {"name": f"{prefix}{list(natures).index(nat)}", "base": base,
                              "depths": md & 0xFF,
                              "anim": 4 if md & 0x8000 else md >> 8,
                              "pd": (md >> 8) & 0x7F if md & 0x8000 else 0,
                              "flags": es["objflags"][idx]}
    shots = [l for l in lines if l["type"] == "shot"]
    report, failures, thumbs = [], 0, []
    images = {s["index"]: Image.open(os.path.join(snapdir, f"{s['index']:04d}.png")).convert("RGB")
              for s in shots}
    # Static background (sky + mountains) per (camera x, horizon) group.
    # Prefer a clean frame with no scenery (capture a step before anything
    # spawns, e.g. step 1); fall back to the per-pixel majority colour.
    statics = {}
    for key in {(s["cx"], s["ligne"]) for s in shots}:
        group = [s for s in shots if (s["cx"], s["ligne"]) == key]
        clean = [s for s in group if not any(checked(o["nature"]) and o["depth"] < 16 for o in s["objs"])]
        if clean:
            im = images[clean[0]["index"]]
            px = im.load()
            statics[key] = {(x, y): px[x, y]
                            for y in range(BORDER_Y, BORDER_Y + 200)
                            for x in range(BORDER_X, BORDER_X + 4 * PLAY_BYTES)}
            report.append(f"background reference: snapshot {clean[0]['index']:04d} "
                          f"(step {clean[0]['step']}, no scenery)")
        else:
            # No clean frame at this horizon: reuse a clean frame with the
            # same camera x, shifted vertically (mountains are drawn relative
            # to the horizon, Ligne_Damier); else the per-pixel majority.
            ref = next((s for s in shots if s["cx"] == key[0] and
                        not any(checked(o["nature"]) and o["depth"] < 16 for o in s["objs"])), None)
            if ref:
                dy = key[1] - ref["ligne"]
                px = images[ref["index"]].load()
                statics[key] = {(x, y): px[x, y - dy]
                                for y in range(BORDER_Y, BORDER_Y + 200)
                                if BORDER_Y <= y - dy < BORDER_Y + 200
                                for x in range(BORDER_X, BORDER_X + 4 * PLAY_BYTES)}
                report.append(f"background for horizon {key[1]}: snapshot "
                              f"{ref['index']:04d} shifted {dy:+d} rows")
            else:
                statics[key] = static_background([images[s["index"]] for s in group]) \
                    if len(group) >= 3 else {}
    unchecked = 0

    for shot in shots:
        img = images[shot["index"]]
        static = statics[(shot["cx"], shot["ligne"])]
        harrier = to_snap(shot["hcol"], shot["hrow"], 16, 48)
        objs = [o for o in shot["objs"] if checked(o["nature"]) and o["depth"] < 16
                and not animated(o)]
        exp = [(o, expected_box(o, shot, decal, frames, hauteur)) for o in objs]
        placed = [(o, e, to_snap(e["col"], e["row"], e["w"], e["h"])) for o, e in exp if e]
        boxes = [b for _, _, b in placed]
        auxb = [b for b in (aux_box(o, shot, decal, frames, hauteur) for o in shot["objs"]
                            if (o["nature"] in AUX or animated(o))
                            and o["depth"] < 16) if b]
        bg = background(img, boxes + [harrier] + auxb)
        report.append(f"step {shot['step']} (snapshot {shot['index']:04d}): "
                      f"camera x={shot['cx']} horizon={shot['ligne']}")

        # Calibration: the Harrier's detected box must match where it was drawn
        # (its leftmost pixel moves with the run animation, so require
        # containment plus a matching top row). Skipped when scenery overlaps.
        hwin = [harrier[0] - 16, harrier[1] - 8, harrier[2] + 16, harrier[3]]
        unmodelled = [o for o in shot["objs"] if not checked(o["nature"]) and o["depth"] < 16]
        if any(overlap(b, hwin) for b in boxes + auxb):
            report.append("  harrier  (an object overlaps it: not checked)")
        elif unmodelled:
            report.append("  harrier  (bullets/explosions on screen: not checked)")
        else:
            hdet = detect(img, bg, hwin, [], static)
            if hdet:
                ok = (hdet[0] >= harrier[0] - TOL and hdet[2] <= harrier[2] + TOL and
                      abs(hdet[1] - harrier[1]) <= TOL)
                report.append(f"  harrier  box ({harrier[0]},{harrier[1]})-({harrier[2]},{harrier[3]}) "
                              f"drawn ({hdet[0]},{hdet[1]})-({hdet[2]},{hdet[3]}) "
                              f"{'OK' if ok else 'GEOMETRY OFF'}")
                failures += not ok

        draw_img = img.copy()
        d = ImageDraw.Draw(draw_img)
        for o, e in exp:
            nm = SLOTS[o['nature']]['name']
            tag = f"  slot {o['slot']} {nm:4s} x={s16((o['hori'] - shot['cx']) & 0xFFFF):+4d} " \
                  f"depth={o['depth']:2d} z={o['z']:3d} alt={o['alt']:3d}"
            if not e:
                report.append(tag + "  -> engine skips (off screen)")
                continue
            box = to_snap(e["col"], e["row"], e["w"], e["h"])
            cb = clip(box)
            if cb[2] <= cb[0] or cb[3] <= cb[1]:
                report.append(tag + f"  expected col={e['col']} row={e['row']} "
                              "-> entirely outside the play area")
                continue
            # Mostly off the left/right edge: the few columns left show only the
            # sprite's edge pixels (rarely its full height): can't be measured
            if cb[2] - cb[0] <= 8 and (cb[2] - cb[0]) < (box[2] - box[0]) / 4:
                unchecked += 1
                report.append(tag + f"  expected col={e['col']} row={e['row']} "
                              f"-> {(cb[2] - cb[0]) // 2} px left on screen: not checked")
                continue
            # Everything else that could own pixels here: other objects (drawn
            # before = underneath, after = on top; either way ambiguous) and
            # the Harrier, which is always drawn last.
            others = [b for oo, _, b in placed if oo is not o] + [harrier] + auxb
            visible = visible_fraction(cb, others)
            exp_txt = f"expected col={e['col']} row={e['row']} {e['w']*2}x{e['h']}px"
            d.rectangle([cb[0], cb[1], cb[2] - 1, cb[3] - 1], outline=(255, 0, 0))
            if visible < 0.3:
                unchecked += 1
                report.append(tag + f"  {exp_txt}  overlapped ({visible:.0%} visible): not checked")
                continue
            win = [box[0] - 16, box[1] - 12, box[2] + 16, box[3] + 12]
            det = detect(img, bg, win, others, static)
            if det is None:
                failures += 1
                report.append(tag + f"  {exp_txt}  FAIL: nothing drawn there")
                continue
            d.rectangle([det[0], det[1], det[2] - 1, det[3] - 1], outline=(0, 255, 255))
            inside = (det[0] >= cb[0] - TOL and det[2] <= cb[2] + TOL and
                      det[1] >= cb[1] - TOL and det[3] <= cb[3] + TOL)
            bottom = det[3] - cb[3]
            bottom_row = [cb[0] + (cb[2] - cb[0]) // 4, cb[3] - 2,
                          cb[2] - (cb[2] - cb[0]) // 4, cb[3]]
            grounded = (o["alt"] & 0xFF) == 0 and cb[3] == box[3]
            bottom_visible = visible_fraction(bottom_row, others) >= 0.5
            check_bottom = grounded and bottom_visible
            ok = inside and (not check_bottom or abs(bottom) <= TOL)
            failures += not ok
            note = "" if check_bottom or not grounded else " (base hidden)"
            report.append(tag + f"  {exp_txt}; drawn x {det[0]-cb[0]:+d}..{det[2]-cb[2]:+d} "
                          f"y {det[1]-cb[1]:+d}..{det[3]-cb[3]:+d}{note}  {'OK' if ok else 'FAIL'}")
        out = os.path.join(outdir, f"shot_{shot['index']:02d}_step{shot['step']}.png")
        big = draw_img.crop((BORDER_X, BORDER_Y, BORDER_X + 512, BORDER_Y + 200))
        big.save(out)
        thumbs.append((shot["step"], big))

    if thumbs:
        cols = 3
        rows = (len(thumbs) + cols - 1) // cols
        sheet = Image.new("RGB", (cols * 512, rows * 214), (40, 40, 40))
        sd = ImageDraw.Draw(sheet)
        for i, (step, im) in enumerate(thumbs):
            x, y = (i % cols) * 512, (i // cols) * 214
            sheet.paste(im, (x, y + 14))
            sd.text((x + 4, y + 1), f"step {step}", fill=(255, 255, 255))
        sheet.save(os.path.join(outdir, "sheet.png"))
    report.append(f"\n{len(shots)} snapshots, {failures} failure(s), "
                  f"{unchecked} object view(s) too overlapped to check")
    text = "\n".join(report)
    open(os.path.join(outdir, "report.txt"), "w").write(text + "\n")
    print(text)
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
