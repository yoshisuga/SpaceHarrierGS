# Level Format

Levels are data, not code. You write a level as JSON in `levels/`,
`tools/levelc.py` compiles it to a binary `.LVL` file, `build.sh` copies that
to `/s/LEVELS/` on the disk, and the engine loads it at startup and runs it.

```
levels/level1.json  --levelc.py-->  build/L1.LVL  --build.sh-->  /s/LEVELS/L1.LVL
                                                                    |
                                       LoadAssets -> $438000 -> InitLevel / RunLevel
```

## Distance, not frames

Events trigger on **distance travelled**, not on frame count. That keeps a
level's pacing the same whatever the frame rate, and the timeline freezes
while the player is dead.

- **Z unit**: 1/16 of a depth step. Object depth (0 = nearest, 15 = horizon)
  is `Z >> 4`.
- **Speed** (`ScrollSpeed`): Z units per frame. 16 = one depth step per
  frame (the original pace). Objects move toward the player by `speed` each
  frame. The ground checkerboard scrolls at `speed / 2`. Valid range 1-48.
- **Step**: the unit of event distance. 1 step = 16 Z units = one depth
  step. `LevelStep` goes up by `speed / 16` per frame, keeping the fraction.
  An event at `dist: 160` fires after the world has moved 160 depth steps,
  which is 160 frames at speed 16.

## Object types

`type` is the object's nature code. Each type has an entry in two engine
tables, indexed the same way:

- `ShapeInfo` (App.Main.s): sprite base, number of depth sizes, animation.
- `ObjFlags` (App.Main.s): behaviour flags.

| Flag | Bit | Meaning |
|------|-----|---------|
| `OF_SOLID` | $01 | Kills the player on contact (depth 0-1, screen overlap) |
| `OF_SHOOT` | $02 | Player bullets can hit it |
| `OF_TALL` | $04 | Bullet hits ignore altitude (tall objects) |
| `OF_LOWHIT` | $08 | Only hits the player at depth 0 when the Harrier is low (row >= 120) |
| `OF_FLY` | $10 | Flying enemy: altitude scale floor of 12 (no horizon crush) |

Scenery types available now:

| Name | `type` | Depth sizes | Flags |
|------|--------|-------------|-------|
| `tree` | 0 | 16 | SOLID, SHOOT, TALL, LOWHIT |
| `rock` | 1 | 8 | SOLID, SHOOT |
| `bush` | 2 | 14 | SHOOT |

An object always spawns at its farthest available depth (`depth sizes - 1`).
For example, rocks only have 8 sizes, so they appear at depth 7.

## Horizontal position and altitude

- `x` is a signed offset in world units from the camera centre at spawn
  time. Objects then move with the camera, so the player dodges by moving
  the Harrier, not by panning. At depth 0 one world unit is about 3.5 screen
  pixels. Practical range is about -128..127; the ambient spread default is 64.
- `alt` is 0-255. 0 is on the ground. The screen lift is `alt * scale / 32`.

## JSON source

```json
{
  "name": "Test Level",
  "theme": 0,
  "speed": 16,
  "events": [
    { "dist": 0,   "op": "ambient", "density": 16, "spread": 64,
      "mix": [ { "type": "tree", "weight": 3 },
               { "type": "bush", "weight": 2 },
               { "type": "rock", "weight": 1, "alt": [56, 87] } ] },
    { "dist": 200, "op": "place", "type": "tree", "x": -40 },
    { "dist": 200, "op": "place", "type": "tree", "x":  40, "indestructible": true },
    { "dist": 400, "op": "speed", "speed": 24 },
    { "dist": 600, "op": "theme", "theme": 2 },
    { "dist": 900, "op": "loop" }
  ]
}
```

Events are sorted by `dist` when compiled. Several events can share a `dist`.

| op | Fields | Effect |
|----|--------|--------|
| `ambient` | `density` 0-255, `spread`, `mix` | Replaces the random scenery generator. Each frame, each free scenery slot spawns with probability `density/256` (the demo used 16). `mix` weights choose the type; each entry can give an `alt` range `[min, max]`. `density: 0` turns ambient spawning off. |
| `place` | `type`, `x`, `alt`=0, `indestructible`=false | Spawns one object at the horizon. |
| `speed` | `speed` | Sets the scroll speed (Z units per frame). |
| `theme` | `theme` 0-4 | Switches the stage colour theme. |
| `loop` | none | Restarts the event list at distance 0 (endless test levels). |
| `end` | none | Stops event processing. Ambient spawning carries on. |

## Binary layout (`.LVL`)

Little-endian. Loaded at `LEVEL_BASE` = `$438000` (bank `$43`, after the
sidebar), max 32 KB.

**Header (16 bytes)**

| Offset | Size | Field |
|--------|------|-------|
| 0 | 4 | Magic `SHLV` |
| 4 | 1 | Format version (1) |
| 5 | 1 | Theme (0-4, `$FF` = keep current) |
| 6 | 2 | Initial speed (Z units per frame) |
| 8 | 2 | Offset of first event (16) |
| 10 | 6 | Reserved (0) |

**Events**: `dist` (word, steps), `op` (byte), `len` (byte, total event
length including these 4 bytes), then parameters. The engine skips an opcode
it doesn't know by using `len`, so new opcodes don't break older engines.

| op | Code | len | Parameters |
|----|------|-----|------------|
| END | $00 | 4 | none |
| SPEED | $01 | 6 | speed (word) |
| AMBIENT | $02 | 8 + 4n | density, spread, count n, pad, then n x [type, cumWeight, altMin, altMax] |
| PLACE | $03 | 10 | type, flags (bit0 = indestructible), x (signed word), alt, pad |
| THEME | $04 | 6 | theme, pad |
| LOOP | $05 | 4 | none |

`cumWeight` is the running total of the mix weights, scaled so the last
entry is 256 (stored as 0 in the byte, meaning 256). The engine draws
`r = random & $FF` and picks the first entry with `r < cumWeight`. At most
8 mix entries.

## Slots

Scenery uses object slots 0-7 (`SCENERY_END`). Level data never names a
slot: the engine picks a free one. Ambient spawning leaves at least 2 slots
free so that `place` events have room. If no slot is free, the `place` is
dropped.

## Testing placement

`tools/leveltest.sh` runs a level in MAME (windowed, headless) and checks
that every object on screen is where the projection in `Print_Shape` puts
it:

```bash
./build.sh                       # only if engine code changed
tools/leveltest.sh levels/test_place.json "4,8,12,16,24,27,30,44,48,52,56"
```

The second argument lists the distances (`LevelStep`) to capture. The
script:

1. compiles the level onto a copy of the game disk (`SpaceHarrier.2mg` is
   left alone);
2. boots it with `tools/mame_levelprobe.lua`, which screenshots each listed
   step and logs the object table shown in that screenshot. Display
   shadowing is off while a frame is drawn, so the screen always shows the
   previous frame; the probe pairs them accordingly;
3. runs `tools/check_level_shots.py`, which recomputes every object's
   screen box, finds the pixels actually drawn there and compares the two.
   The Harrier is checked too, which confirms the screenshot geometry.

Output goes to `.mametest/levelcheck/`: `report.txt`, one annotated image
per step (red = expected box, cyan = drawn pixels) and `sheet.png`. The
script exits with status 1 if any object is missing or misplaced by more
than 2 pixels.

Objects whose sprite would start past either screen edge are skipped by
the engine and reported as "off screen". Sprites that overhang the left or
right edge write into bytes that `TSBScreen` never copies to the display,
so the sidebar stays intact.
