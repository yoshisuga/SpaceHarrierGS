"""Generates levels/demo_showcase.json: a tour of everything built so far.
Re-run after tweaking. Distances are in steps (1 per frame at speed 16),
listed here from the end of a quiet START (100 steps: just the "get ready"
banner over empty ground) and shifted by it when the file is written.

  0    trees on the ground, rocks in the sky; a wave of ships crosses and
       dives
  160  ambient towers and trees, then 5 gates in a row: three towers side
       by side with an opening that moves left and right
  400  mammoths and trees (ambient, plus mammoths placed in pairs); a
       second wave of ships
  590  theme change
  620  8 fast hexas on a ring: spiral in, spin, tip into a carousel, burst
  Rocks float overhead in every ambient mix (the level's 4 scenery types:
  tree, rock, tower, mammoth).
  ~950 theme change back, then the dragon boss, flying figure 8 laps
       until it is shot down; then the level loops back to the start
"""
import json, math, os

STEP = 4                         # path keys every 4 frames (smooth paths)
START = 100                      # empty ground at the start to get ready


def ring(t, lap, rx, ra, alt0, depth, tilt=0.0, damp=0.0):
    """A point on a turning ring (tilt 0 = face-on, 1 = lying flat)."""
    a = 2 * math.pi * t / lap
    s, c = math.sin(a), math.cos(a)
    return {"x": round(rx * c),
            "alt": min(250, max(4, round((alt0 + ra * s) * (1 - tilt)
                                         + (45 + 45 * s) * tilt))),
            "depth": round(max(0.0, depth + damp * tilt * s), 2)}


def build(sections):
    keys, t0 = [], 0
    for n, fn in sections:
        for t in range(0, n, STEP):
            keys.append(dict(t=t0 + t, **fn(t0 + t, t / n)))
        t0 += n
    keys.append(dict(t=t0, **sections[-1][1](t0, 1.0)))
    return keys, t0


def open_ranges(keys, limit=1.3):
    """Frames where the path is close in front (no collisions there)."""
    out, start = [], None
    for k in keys:
        near = k["depth"] < limit
        if near and start is None:
            start = k["t"]
        if not near and start is not None:
            out.append([start, k["t"] - 1]); start = None
    if start is not None:
        out.append([start, keys[-1]["t"]])
    return out


# fast hexa ring: a 40-frame lap, 8 hexas 5 frames apart
LAP = 40
R = dict(lap=LAP, rx=24, ra=62, alt0=86)
ring_keys, ring_len = build([
    (LAP,     lambda t, f: ring(t, depth=11 - 8 * f, **{**R, "rx": R["rx"] * (0.3 + 0.7 * f),
                                                       "ra": R["ra"] * (0.3 + 0.7 * f)})),
    (LAP * 2, lambda t, f: ring(t, depth=3, **R)),                        # face-on spin
    (LAP // 2, lambda t, f: ring(t, depth=3, tilt=f, damp=2.6, **R)),     # tip over
    (LAP * 2, lambda t, f: ring(t, depth=3, tilt=1, damp=2.6, **R)),      # carousel
    (LAP // 2, lambda t, f: ring(t, depth=3, tilt=1 - f, damp=2.6, **R)), # stand up
    (LAP,     lambda t, f: ring(t, depth=3 + 8 * f,                       # burst out
                                **{**R, "rx": R["rx"] * (1 + 1.5 * f),
                                   "ra": R["ra"] * (1 + 1.0 * f)})),
])

paths = {
    # level 1's first wave: cross high and far, then dive at the player
    "cross_and_dive": {"keys": [
        {"t": 0, "x": -80, "alt": 255, "depth": 6},
        {"t": 40, "x": 66, "alt": 255, "depth": 6},
        {"t": 60, "x": -12, "alt": 20, "depth": 0},
        {"t": 66, "x": -40, "alt": 0, "depth": 0}], "loop": None},
    # second ships wave: in from the horizon, swing across, climb away
    "swoop": {"smooth": True, "keys": [
        {"t": 0, "x": 50, "alt": 60, "depth": 12},
        {"t": 24, "x": 10, "alt": 90, "depth": 5},
        {"t": 40, "x": -40, "alt": 130, "depth": 3},
        {"t": 56, "x": -10, "alt": 200, "depth": 8},
        {"t": 70, "x": 40, "alt": 240, "depth": 14}], "loop": None},
    "hexa_ring": {"keys": ring_keys, "smooth": True,
                  "open": open_ranges(ring_keys), "loop": None},
    # the dragon's three figure 8 laps (levels/bosses/dragon.json)
    "dragon_eight3": {"smooth": True, "keys": [
        {"t": 0, "x": 60, "alt": 110, "depth": 12},
        {"t": 16, "figure8": {"far": 10, "alt_far": 95, "near_width": 0, "near_linger": 0.4,
                              "period": 110, "width": 20, "near": 0, "alt_near": 50}},
        {"t": 126, "figure8": {"far": 10, "alt_far": 95, "near_width": 0, "near_linger": 0.4,
                               "period": 96, "width": 26, "near": 0, "alt_near": 45,
                               "flip": True, "dive_x": -10}},
        {"t": 222, "figure8": {"far": 10, "alt_far": 95, "near_width": 0, "near_linger": 0.4,
                               "period": 124, "width": 14, "near": 2, "alt_near": 60,
                               "dive_x": 10}}],
        "loop": 16,                # keeps flying its laps until shot down
        "bursts": [{"t": 38, "count": 4, "every": 3}, {"t": 145, "count": 4, "every": 3},
                   {"t": 247, "count": 4, "every": 3}]},
}

SKY_ROCK = {"type": "rock", "weight": 1, "alt": [70, 160]}   # rocks float

# Gates: three towers side by side with an opening (opening centre, side
# of the third tower). Each opening is 30 units wide between tower centres.
GATES = [(0, +1), (-30, +1), (30, -1), (0, -1), (-22, +1)]
GATE0, GATE_GAP = 250, 30          # first gate, steps between gates
S = GATE0 + GATE_GAP * (len(GATES) - 1) + 30 - 340   # shift for the sections after the gates
gate_events = []
for i, (o, side) in enumerate(GATES):
    d = GATE0 + i * GATE_GAP
    for x in (o - 15, o + 15, o + side * 28):
        gate_events.append({"dist": d, "op": "place", "type": "tower", "x": x})

HEXA_AT = 560 + S
BOSS_AT = HEXA_AT + ring_len + 7 * (LAP // 8) + 30

events = [
    # 1. trees on the ground, rocks in the sky
    {"dist": 0, "op": "ambient", "density": 18, "spread": 100,
     "mix": [{"type": "tree", "weight": 3}, dict(SKY_ROCK, weight=2)]},
    {"dist": 40, "op": "wave", "type": "ship", "path": "cross_and_dive",
     "count": 6, "interval": 5, "sight": True},

    # 2. towers, then a run of gates to fly through
    {"dist": 160, "op": "ambient", "density": 22, "spread": 110,
     "mix": [{"type": "tower", "weight": 2}, {"type": "tree", "weight": 1}, SKY_ROCK]},
    {"dist": GATE0 - 30, "op": "ambient", "density": 0},
] + gate_events + [
    # 3. mammoths and trees, rocks overhead
    {"dist": 340 + S, "op": "ambient", "density": 20, "spread": 100,
     "mix": [{"type": "mammoth", "weight": 2}, {"type": "tree", "weight": 2}, SKY_ROCK]},
    {"dist": 360 + S, "op": "place", "type": "mammoth", "x": -34},
    {"dist": 360 + S, "op": "place", "type": "mammoth", "x": 34},
    {"dist": 400 + S, "op": "wave", "type": "ship", "path": "swoop", "count": 6,
     "interval": 4, "alternate": True, "sight": True},
    {"dist": 440 + S, "op": "place", "type": "mammoth", "x": -20},
    {"dist": 440 + S, "op": "place", "type": "mammoth", "x": 20},
    {"dist": 500 + S, "op": "ambient", "density": 8, "spread": 120,
     "mix": [{"type": "tree", "weight": 1}, SKY_ROCK]},

    # 4. theme change, then the hexa ring
    {"dist": 530 + S, "op": "theme", "theme": 2},
    {"dist": 530 + S, "op": "backdrop", "name": "forest"},
    {"dist": 530 + S, "op": "text", "text": "Into the forest", "row": 60, "frames": 90},
    {"dist": HEXA_AT, "op": "wave", "type": "hexa", "path": "hexa_ring",
     "count": 8, "interval": LAP // 8},

    # 5. the dragon (no trees: its colours recolour the greens)
    {"dist": BOSS_AT - 40, "op": "ambient", "density": 6, "spread": 120,
     "mix": [SKY_ROCK]},
    {"dist": BOSS_AT - 10, "op": "theme", "theme": 0},
    # city skyline for the boss (the forest's greens are the dragon's
    # damage colours 5, C, D: they would change with every hit)
    {"dist": BOSS_AT - 10, "op": "backdrop", "name": "city"},
    {"dist": BOSS_AT - 30, "op": "text", "text": "Warning!", "row": 48, "frames": 60,
     "colour": 9},
    {"dist": BOSS_AT - 30, "op": "text", "text": "Dragon approaching", "row": 60,
     "frames": 60},
    {"dist": BOSS_AT, "op": "boss", "type": "dragon", "path": "dragon_eight3",
     "segments": 5, "health": 16, "x": 0, "music": "boss1",
     "damage_palette": [{"5": "093", "C": "0D5", "D": "062"},
                        {"5": "8A1", "C": "BC2", "D": "560"},
                        {"5": "874", "C": "B95", "D": "542"},
                        {"5": "644", "C": "933", "D": "411"}]},
    # once the dragon is destroyed, start over
    {"dist": BOSS_AT + 30, "op": "wait_boss"},
    {"dist": BOSS_AT + 31, "op": "loop"},
]

# Everything starts after the quiet stretch (the banner at 0 is the compiler's)
for e in events:
    e["dist"] += START

level = {
    "name": "Showcase: trees and rocks, towers and a gate, mammoths, ships, "
            "a fast hexa ring, theme change, forest and city backdrops, text, dragon boss",
    "theme": 0,
    "backdrop": "mountains",       # back to the mountains when the level loops
    "speed": 16,
    "enemies": ["ship", "hexa"],
    "scenery": ["tree", "rock", "tower", "mammoth"],
    "editor_frames": START + BOSS_AT + 500,
    "probe_steps": [1] + [START + d for d in (
                    70, 220, GATE0 + 13, GATE0 + GATE_GAP + 13, GATE0 + 2 * GATE_GAP + 13,
                    GATE0 + 3 * GATE_GAP + 13, 380 + S, 430 + S, 545 + S, HEXA_AT + 100,
                    HEXA_AT + 190, BOSS_AT + 60, BOSS_AT + 140)],
    "probe_trace": True,
    "probe_frames": START + BOSS_AT + 160,
    "probe_invincible": True,
    "paths": paths,
    "events": events,
}
out = os.path.join(os.path.dirname(__file__), "..", "..", "levels", "demo_showcase.json")
with open(out, "w") as f:
    json.dump(level, f, indent=1)
print(f"quiet until {START}; hexa ring {ring_len} frames at {START + HEXA_AT}; "
      f"boss at {START + BOSS_AT}; "
      f"hexa open {paths['hexa_ring']['open']}")
