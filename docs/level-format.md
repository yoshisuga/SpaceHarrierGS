# Level Format

Levels are data, not code. You write a level as JSON in `levels/`,
`tools/levelc.py` compiles it to a binary `.LVL` file, `build.sh` copies that
to `/s/LEVELS/` on the disk, and the engine loads it at startup and runs it.

```
levels/level1.json  --levelc.py-->  build/L1.LVL  --build.sh-->  /s/LEVELS/L1.LVL
                                                                    |
                                       LoadAssets -> $438000 -> InitLevel / RunLevel
```

## At a glance

You edit the JSON. The web editor (`python3 tools/editor/server.py`,
docs/editor.md) previews it live as the engine will play it, and the test
tools check it in MAME. (The old `tools/level_editor.py`, `wave_editor.py`
and `path_editor.py` predate this format and don't read or write it.)

**Level events** (trigger on distance travelled; paused while the player
is dead):

| Event | Does |
|---|---|
| `place` | Put a scenery object (one of the level's `scenery` types) at an exact x / altitude (optionally indestructible) |
| `ambient` | Random scenery: weighted type mix, density, spread, altitude range per type |
| `speed` | Forward speed (1-48; 16 = normal) |
| `theme` | Colour theme (0-4) |
| `wave` | Enemies on a path: a line (`count`, `interval`, `dx`, `mirror`, `alternate`, `sight`) or a `formation` (per-member x/altitude offset, delay, mirror) |
| `boss` | A dragon: head on a path, a contiguous body of up to 7 segments, `health` hits, optional colours (see Bosses) |
| `wait_boss` | Hold the events after it until the boss is gone |
| `text` | Show a message anywhere on screen for some frames (docs/text.md) |
| `backdrop` | Switch the band above the horizon: mountains or the level's own (docs/backdrops.md) |
| `loop` / `end` | Restart from distance 0 / stop events |

**Enemy paths** (timed in frames): `keys` (x, altitude, depth; straight
lines between keys, or curves with `smooth`; a key can be a whole
`figure8`), `fire` (aimed bullet on those frames) and `bursts` (a flurry
of them), `open` (trident opens
up at any depth and can't collide), `shield` (immune to shots; `"closed"` =
whenever not open), `repeat` (play N times), `loop` (jump back instead of
ending). Enemy types: any in `sprites/*.json` (`ship`, `robot`, `trident`,
`hexa`, `drone`...); each level loads up to 4 of them (`"enemies"`) and up
to 4 scenery types (`"scenery"`), see docs/sprites.md.

**The engine handles**: free-slot allocation (level data never names a
slot), up to 8 scenery objects, 8 enemies and 8 enemy bullets at once,
collisions by real sprite overlap (player hits and shots).

**Workflow**:

```bash
# edit levels/level1.json (the level on the game disk; the old engine-test level is levels/engine_test.json), then:
./build.sh                                     # compile level + game, update SpaceHarrier.2mg
tools/leveltest.sh levels/test_formation.json  # run any level in MAME, checked; leaves it on test/test.hdv
tools/play.sh levels/demo_showcase.json        # just put a level on test/test.hdv (no MAME run, no checks)
tools/runtests.sh                              # run every levels/test_*.json
```

**Not supported yet**: enemies that react to the player mid-path, conditions
other than `wait_boss` ("wait until this wave is destroyed"), several levels
per game, editing in the editor (it previews; you edit the JSON).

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
| `OF_SOLID` | $01 | Kills the player on contact (see Collisions below) |
| `OF_SHOOT` | $02 | Player bullets can hit it |
| `OF_TALL` | $04 | Bullet hits ignore altitude (tall objects) |
| `OF_FLY` | $10 | Flying enemy: altitude scale floor of 12 (no horizon crush) |
| `OF_INDESTR` | $20 | Scenery: indestructible wherever it spawns (placed or ambient) |

Each level picks up to 4 scenery types with `"scenery": [...]` (sprite
types with `"kind": "scenery"`, docs/sprites.md); `place` and `ambient`
may only use those. Without `"scenery"` the level gets the default set:

| Name | Nature | Depth sizes | Flags |
|------|--------|-------------|-------|
| `tree` | 0 | 16 | SOLID, SHOOT, TALL |
| `rock` | 1 | 8 | SOLID, SHOOT |
| `bush` | 2 | 14 | SHOOT |

Scenery slot *i* has nature 0, 1, 2 or `$8B`. Other types: `tower` (a
placeholder column, 40x147 at depth 0, SOLID, SHOOT, TALL, INDESTRUCTIBLE),
or any image imported with the sprite tool.

An object always spawns at its farthest available depth (`depth sizes - 1`).
For example, rocks only have 8 sizes, so they appear at depth 7.

## Horizontal position and altitude

- `x` is the object's **centre**, as a signed offset in world units from
  the camera centre at spawn time (sprites are drawn centred on it).
  Objects then move with the camera, so the player dodges by moving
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
| `wait_boss` | none | Holds the event list here while a boss is alive (shot down or flown off ends it). Distance keeps counting, so the events after it that are already due fire the moment the boss is gone: `wait_boss` then `loop` restarts the level once the dragon is destroyed. Binary: WAIT_BOSS (opcode 9, 4 bytes). |
| `text` | `text`, `row`=40, `x`="center", `colour`=15, `frames`=90, `font`="small" | Shows a message (docs/text.md); `"font": "title"` uses the large multi-colour title font. Levels open with a welcome banner unless `"banner": false`. |
| `backdrop` | `name` | Switches the backdrop (docs/backdrops.md). A top-level `"backdrop"` sets the starting one. |
| `music` | `name` | Switches the song (docs/music.md): `"main"` is `MUSIC.NTP`, any other name is `music/<name>.ntp` (up to 8 letters/digits, at most 3 per level besides main). Songs load at level start; a missing song is ignored. |
| `end` | none | Stops event processing. Ambient spawning carries on. |

## Enemy paths and waves

Enemies follow **paths**: routes over time (game frames, not distance),
defined once at the top level of the JSON and used by `wave` events.

```json
"paths": {
  "rise_and_away": {
    "keys": [ { "t": 0,  "x": 0,  "alt": 0,   "depth": 3 },
              { "t": 18, "x": 0,  "alt": 150, "depth": 3 },
              { "t": 40, "x": 10, "alt": 110, "depth": 14 } ],
    "fire": [20],
    "loop": null
  }
},
"events": [
  { "dist": 5, "op": "wave", "type": "ship", "path": "rise_and_away",
    "count": 5, "interval": 6, "x": -24, "dx": 12 }
]
```

- **Keys** are interpolated at every frame from `t: 0` to the last key:
  in straight lines, or with `"smooth": true` on the path along a curve
  through them (each key's direction comes from its neighbours; on a
  looping path whose last key is where the loop frame is, the curve wraps
  round seamlessly). The compiler stores one position per frame either
  way, so smooth paths cost nothing in the game. `x` is relative to the camera (like scenery) plus the member's
  offset, from -128 to 127. `alt` is 0-255. `depth` is 0 (at the player)
  to 15 (the horizon) and can be fractional (`z = depth * 16`): enemies are drawn at their exact in-between depth, so they slide smoothly instead of jumping at each whole depth (only the sprite size steps).
- **`fire`** lists the path frames on which the enemy fires one bullet
  aimed at the Harrier (the enemy-bullet system: the player shot spun and
  scaled by `tools/make_ebullet.py`, spinning at depths 0-5; at most 8 in
  flight).
- **`bursts`** adds a flurry to `fire`: `[{ "t": 32, "count": 4, "every": 3 }]`
  fires `count` (1-8) shots, one every `every` frames from frame `t`.
  On a figure 8 the approach (far tip to near tip) is the first half of
  each lap, so two bursts in that half fire twice on the way in.
- **`open`** lists frame ranges `[from, to]` (inclusive) in which the
  enemy cannot collide with the player (it is hovering in front), and an
  enemy with full-size poses (the trident, `anim_depths` 0) plays its open
  animation at whatever depth it is at; otherwise those only animate at
  depth 0. Types imported with per-depth poses animate at their nearest
  depths all the time. Example: hover at depth 2
  with `"open": [[12, 24]]` so its bullets travel to the player.
- **`shield`** makes the enemy immune to shots on some frames: a list of
  ranges `[[from, to]]`, or `"closed"` for every frame that isn't `open`.
  A shot that hits a shielded enemy is stopped and the enemy survives
  (the same per-slot indestructible bit as placed scenery).
- **`loop`** is the frame to jump back to after the last one, or `null`
  to remove the enemy when the path ends.

**Figure 8**: a key with a `figure8` instead of x/alt/depth expands into
a figure 8 lying flat on the ground (seen from above), starting at its
`t`. Use it with `"smooth": true`.

```json
"boss_eight": {
  "smooth": true,
  "keys": [ { "t": 0,  "x": 60, "alt": 110, "depth": 12 },
            { "t": 24, "figure8": { "period": 160, "width": 20, "near": 0, "far": 10,
                                    "alt_near": 45, "alt_far": 95 } } ],
  "loop": 24
}
```

- `period`: frames per lap (whole number, at least 8); `laps` (default 1).
- `lobes`: `"near_far"` (default) puts one lobe close to the player and
  one far away, crossing at mid depth. It starts at the far tip, sweeps
  right and in, crosses, swings left, comes straight at the player at the
  near tip, swings right and crosses back. `"left_right"` puts the lobes
  either side, crossing in the middle (its closest points are off to the
  sides: up close only about x -20..20 is on screen).
- `width`: how far it swings either side (x). `near` / `far`: the depth
  range (0-15). `alt_near` / `alt_far`: the height at the near and far
  ends, in between by depth (or one `alt`). `flip`: mirror left/right.
- `near_width` (0-1, default 1): narrows the swing towards the near tip
  (full `width` at `far`, `near_width` x `width` at `near`). With `0` and
  `near: 0` the near tip becomes a dive: the head comes in at the centre,
  touches depth 0 and turns back out, with the body following it in,
  instead of sweeping across the screen at depth 0.
- `near_linger` (0.2-1, default 1): how long it stays close up. Below 1
  the near tip becomes a quick turn instead of a slow arc (`0.4`: about 5
  frames at depth 0 on a 110-frame lap, against about 22 at `1`).
- `dive_x`: moves the near tip sideways (e.g. `-10` dives in left of
  centre); the far tip stays at x 0.
- **Varied laps:** list several `figure8` keys one after another, each at
  the `t` where the previous one ends (`t + period`). Every lap starts and
  ends at the far tip at x 0, so laps with the same `far` and `alt_far`
  join up; change `period` (speed), `width`, `flip`, `near` (a lap with
  `near: 2` is a feint that never reaches the player), `alt_near` or
  `dive_x` per lap. `loop` back to the first lap's `t` to repeat them all.
  Give each lap its own entry in `bursts`.
- To loop it, set the path's `loop` to the figure 8's `t`: the last key
  is back at the start, so a smooth path flows straight into the next lap.
- Up close, keep the height low enough for the sprite to fit on screen:
  the dragon's head at depth 0 needs `alt` about 60 or less.

**`repeat`** (optional, 1-16) plays the path's keys that many times back
to back, fire frames included (the compiler unrolls them).

**Formations**: give a `wave` a `"formation"` list instead of `count` /
`interval` / `dx`. Each entry is one member: `x` offset (added to the
wave's `x`), `alt` offset (-128..127, added to the path altitude, clamped
to 0-255), `delay` (frames after the first; default 0, so all appear
together) and `mirror`. Compiled as a FORMATION event.

Example (`levels/test_formation.json`): a triangle of tridents appears in
the distance, advances and hovers open at depth 2 (shootable only while
open), fires, retreats, and does it twice:

```json
"paths": {
  "advance_retreat": {
    "keys": [ { "t": 0,  "x": 0, "alt": 40, "depth": 10 },
              { "t": 12, "x": 0, "alt": 40, "depth": 2 },
              { "t": 24, "x": 0, "alt": 40, "depth": 2 },
              { "t": 36, "x": 0, "alt": 40, "depth": 10 } ],
    "open": [[12, 24]],
    "shield": "closed",
    "fire": [17],
    "repeat": 2
  }
},
"events": [
  { "dist": 3, "op": "wave", "type": "trident", "path": "advance_retreat",
    "formation": [ { "x": 0,   "alt": 40 },
                   { "x": -22, "alt": 0 },
                   { "x": 22,  "alt": 0 } ] },
  { "dist": 85, "op": "loop" }
]
```

Hover at depth 2 or more so its bullets have room to travel to the player;
wing x up to about +/-28 keeps an open trident on screen at depth 2.

**`wave`** spawns `count` enemies (1-8, as many as there are free enemy
slots) of `type` on `path`. Member *i* starts `i * interval` frames after
the first, at x offset `x + i * dx`. `"mirror": true` flips the path left
to right for every member; `"alternate": true` flips every other member.
`"sight": true` plays the `sight` sound effect as each member appears
(docs/sound.md; also for a `formation`). Bosses never play it.
The `type` must be one of the level's enemy set: the top-level
`"enemies": [...]` (1-4 names from `sprites/*.json`), default
`["ship", "robot", "trident"]`. The set is loaded at level start into the
engine's 4 enemy slots (natures `$83`, `$84`, `$85`, `$8A` in order);
docs/sprites.md describes the sprite files and how to add a type.

| Type | Sprites |
|---|---|
| `ship` | 15 distance sizes |
| `robot` | 15 distance sizes |
| `trident` | 5 distance sizes (depth 0-4; farther away it uses the smallest), plus 4 animation frames played at depth 0 |

All three are flying types (`fly`: altitude scale floor of 12), solid
and shootable; each type's flags are in its sprites/*.json.

A shot enemy explodes and leaves its path. A path enemy hits the player by
the same rule as scenery: Z below 16 and its sprite overlapping the Harrier
hitbox.

## Bosses

```json
{ "dist": 10, "op": "boss", "type": "dragon", "path": "my_boss_path",
  "segments": 5, "health": 12, "x": 0, "overlap": 0.4 }
```

- The **head** is a path enemy: it follows `path` like a wave member, so
  `fire`, `shield`, `open`, `repeat` and `loop` all work on it. Only the
  head takes damage: `health` hits (1-255), then the head and every body
  segment explode together.
- The **body** (`segments`, 1-7) trails behind the head as one continuous
  chain. Its positions are not simulated in the game: the compiler walks
  back along the head's route and places each segment so its ground point
  sits `overlap` x the average sprite width from the one in front
  (default 0.4, smaller = tighter), using the engine's exact projection
  (whole-number depth, integer maths) and the real dragon sprite sizes.
  It also stops a segment early if its on-screen box would stop
  overlapping the one in front (a head-on dive barely moves the ground
  points but the sprites shrink apart), with a deeper overlap required on
  the head (its drawn pixels are round), and when a segment is mostly
  hidden behind the sprite in front, the next one must reach that sprite.
  So the chain stays joined at any speed, distance and direction. Each segment uses
  the approaching (Mid) or moving-away (Back) sprites by its own direction.
  The body is solid, and shots that hit it are **deflected**: they glance
  off sideways (away from the segment's centre) and climb until they leave
  the screen, hitting nothing else. The same happens to any enemy that
  can't be hurt right now (a shielded trident), and to indestructible
  scenery (towers, an `"indestructible"` place).
- Before frame 0 a **looping** path wraps around, so the body follows where
  the dragon was on its previous lap; a **non-looping** path extends
  backward along its first leg, so the dragon arrives already stretched
  out. If the head's path ends (no `loop`), the whole dragon leaves.
- **Colours** (optional): `"palette"` recolours some of the game's 16
  colour slots while the boss is alive, either one set or a list that
  cycles every `palette_every` frames (default 8):

  ```json
  "palette": [ { "C": "F60", "D": "A20" }, { "C": "FA0", "D": "C40" } ],
  "palette_every": 4
  ```

  Keys are colour slots (hex digit), values IIgs colours as 3 hex digits
  R G B (0-F each). Every set must list the same slots. The original
  colours come back when the boss is destroyed or leaves.

  **Damage colours**: `"damage_palette"` instead of `"palette"` picks the
  set by hits taken, spread evenly over `health`: with 4 sets and
  `"health": 16`, hits 0-3 show set 0, 4-7 set 1, 8-11 set 2, 12-15 set 3,
  and the 16th hit destroys it. The test dragon goes emerald, olive, tan,
  crimson:

  ```json
  "health": 16,
  "damage_palette": [ { "5": "093", "C": "0D5", "D": "062" },
                      { "5": "8A1", "C": "BC2", "D": "560" },
                      { "5": "874", "C": "B95", "D": "542" },
                      { "5": "644", "C": "933", "D": "411" } ]
  ```
  The game has ONE 16-colour palette, shared by everything, so a slot
  changes everywhere on screen, not just on the dragon:

  | Slot | Normal | Dragon | Also used by |
  |---|---|---|---|
  | C | $0D4 green | body/head green | trees, bushes |
  | D | $062 dark green | body/head dark green | trees, bushes |
  | 5 | $092 green | some green | trees, bushes, the Harrier's shadow |
  | 8, 9, A | orange, yellow, red | belly | the Harrier, explosions, shots |
  | F | white | eyes, horns | the Harrier, shots |

  C and D recolour the dragon and only the green scenery, so they're the
  safe ones (keep trees out of the boss fight, or accept them recoloured).
  0, 1, 4 and E can't be changed (transparent, sidebar, checkerboard).
- `"music": "boss1"` on a boss event plays `music/boss1.ntp` when the boss
  appears and switches back to `MUSIC.NTP` when it is shot down (levelc
  adds a MUSIC event with flag bit 0 just before the boss).
- One boss at a time; it needs `segments + 1` consecutive free enemy slots.
  The head takes the lowest slot (shots test it first).
- Binary: BOSS event (opcode 8, 14 bytes): type, path index, segments,
  health, x (word), body table offset (word), palette table offset (word,
  0 = none). Body table: segments (byte), frames (word), then per head
  path frame, per segment: x (signed), alt, z, flags (bit 0 = moving
  away). Palette table: sets, frames per set (0 = damage palette), slots
  n, pad, n x slot*2 (words), then per set n colours (words); a damage
  palette then has one byte per hit taken (0 .. health-1) giving the set.

Tests: `levels/test_boss_chain.json` (the screenshots must show the dragon
as ONE connected piece along its whole route; `tools/check_boss.py` counts
connected blobs of drawn pixels) and `levels/test_boss.json` (shot down
after `health` hits). Both fly three different figure 8 laps (down the middle; wider, faster,
diving left; tight, slow, a feint to the right that stays at depth 2), with
quick turns at depth 0 (`near_width: 0`, `near_linger: 0.4`), one burst per approach and
a damage palette; the checker also verifies the palette slots (in a
ground and a sky palette) against the hits taken every frame, that they're
restored after, and (`"expect_deflect": true`) that shots glance off the
body.

## Collisions

The player is hit by an `OF_SOLID` object when both are true in the same
frame:

1. **It reaches the player's plane.** For scenery: `Z < max(16, speed)`,
   meaning it would pass the player within one frame. A fast speed can't
   skip over it. Path enemies (wave members, the dragon's head): `Z < 16`,
   depth 0. The dragon's body and enemy bullets: depth 0. So nothing
   hits the player until it is at the closest depth.
2. **Its drawn sprite box overlaps the Harrier hitbox.** The box is the
   sprite's real width (`Shape_Largeur`, recorded when the sprite is
   compiled) by its height (`Shape_Hauteur`), at its screen position. The
   hitbox is the Harrier's body: bytes `HIT_X0..HIT_X1` (4..12) and rows
   `HIT_Y0..HIT_Y1` (6..46) of the 16-byte x 48-row sprite.

So the player can fly over a tree, under a rock, or between two trees, and
only a real overlap counts.

**Player shots** (`CheckCollisions`) destroy an `OF_SHOOT` object when the
bullet's depth is within 1 of the target's and their sprites overlap
horizontally at the target's depth: `|dx| * Decalage_Y[depth] / 16` (the
on-screen distance between centres, in bytes) is less than half the sum of
the two sprite widths. Altitude must be within 24 units unless the type is
`OF_TALL`. An indestructible scenery object, or an enemy that can't be hurt
(dragon body, shield), deflects the bullet and survives (sound `deflect`,
docs/sound.md).

## Binary layout (`.LVL`)

Little-endian. Loaded at `LEVEL_BASE` = `$438000` (bank `$43`, after the
sidebar), max 32 KB.

**Header (18 bytes)**

| Offset | Size | Field |
|--------|------|-------|
| 0 | 4 | Magic `SHLV` |
| 4 | 1 | Format version (1) |
| 5 | 1 | Theme (0-4, `$FF` = keep current) |
| 6 | 2 | Initial speed (Z units per frame) |
| 8 | 2 | Offset of first event |
| 10 | 2 | Offset of the path table (0 = no paths) |
| 12 | 2 | Offset of the enemy set table (0 = default set; docs/sprites.md) |
| 14 | 2 | Offset of the scenery set table (0 = default set) |
| 16 | 2 | Offset of the backdrop table (0 = none; docs/backdrops.md) |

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
| WAVE | $06 | 12 | type, path index, count, interval, dx (signed), flags (bit0 mirror, bit1 alternate, bit2 sight), x (signed word) |
| FORMATION | $07 | 8 + 6n | type, path index, count n, flags (bit2 sight), then n x [x (signed word), alt offset (signed byte), delay, mirror, pad] |
| BOSS | $08 | 14 | see Bosses |
| WAIT_BOSS | $09 | 4 | none |
| TEXT | $0A | 10 + n + 1, even | row, byte column, colour, flags (bit0 = title font), frames (word, 0 = stays), text, 0 |
| BACKDROP | $0B | 6 | backdrop (0 = mountains, 1-6 = the level's), pad |
| MUSIC | $0C | 10 + n, even | song slot (0 = main; set by the game at load, $FF until then), flags (bit0 = back to main when the boss dies), path length n (word), path (`SONGS/<NAME>.NTP`, empty for main), pad |

**Path table** (at the header's offset): count (word), then one word per
path giving the path's offset in the file. **Path**: frame count (word),
loop frame (word, `$FFFF` = none), then 4 bytes per frame: x (signed),
alt, z, flags (bit 0 = fire this frame).

`cumWeight` is the running total of the mix weights, scaled so the last
entry is 256 (stored as 0 in the byte, meaning 256). The engine draws
`r = random & $FF` and picks the first entry with `r < cumWeight`. At most
8 mix entries.

## Slots

Scenery uses object slots 0-7 (`SCENERY_END`). Level data never names a
slot: the engine picks a free one. Ambient spawning leaves at least 2 slots
free so that `place` events have room. If no slot is free, the `place` is
dropped.

## Testing

Run every test level (`levels/test_*.json`) and get a pass/fail summary:

```bash
tools/runtests.sh
```

| Test level | Checks |
|---|---|
| `test_place` | Mixed objects drawn at the projected position |
| `test_row4` | Four trees side by side, centred |
| `test_collide` | Player hit/miss cases |
| `test_shoot` | Player shots: destroyed/survives cases |
| `test_events` | Timeline frame by frame: distance, SPEED, THEME (palette and ground colours), LOOP, movement, spawn depth |
| `test_ambient` | Random scenery stays within type mix, spread, altitude, density 0 and slot reserve |
| `test_wave`, `test_enemies`, `test_formation`, `test_level1_wave1*` | Paths, lines, mirror/alternate, formations; level 1's first wave (and a hit by it) |
| `test_bullets` | 8 enemy bullets in flight at once |
| `test_shield`, `test_shoot_enemy` | Tridents can only be shot while open |
| `test_boss`, `test_boss_chain`, `test_wait_boss` | Dragon shot down, drawn as one piece, and `wait_boss` |
| `test_enemyset`, `test_scenery`, `test_import`, `test_hexa`, `test_mammoth` | Per-level sprite sets, imported sprites, per-depth animation |
| `test_text` | Text events: banner, stays, ground, replace, clear, 4 at once |
| `test_title` | Title font: stage title in the sky beside small text, on the ground, 14 letters, cleared |
| `test_backdrop` | Backdrop switches: mountains, city, forest, back |

Each run also compares the editor's simulator (`tools/levelsim.py`) with
the MAME trace frame by frame for levels with `"probe_trace": true`.

Each level stores the steps to screenshot in `"probe_steps"`. Test-only keys
(all `probe_*`, `check_*`, `expect*`, `why`) are ignored by the compiler.
`"probe_trace": true` logs every game frame; `"probe_frames": N` stops
after N frames. Tests always pin the Harrier (default column 60, row 140)
and run MAME with `-nomouse`, so moving your own mouse can't disturb them.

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

Output goes to `test/levelcheck/`: `report.txt`, one annotated image
per step (red = expected box, cyan = drawn pixels) and `sheet.png`. The
script exits with status 1 if any object is missing or misplaced by more
than 2 pixels.

**Collision tests**: give `place` events `"expect": "hit"` or `"miss"`
(and a `"why"` note) and `tools/leveltest.sh` also runs
`tools/check_collisions.py`, which matches each logged player hit to the
object that caused it. A test-only `"probe_harrier": [{"step", "col",
"row"}]` list moves the Harrier when `LevelStep` reaches each step. The
compiler ignores `expect`, `why` and `probe_harrier`. See
`levels/test_collide.json`:

```bash
tools/leveltest.sh levels/test_collide.json "1,45,70,87,143,165,200"
```

Screenshots of frames where the player is dead are skipped.

**Shooting tests**: give `place` events `"expect_shot": "destroyed"` or
`"survives"`, and list fire presses (steps) in a test-only `"probe_fire"`.
`"probe_invincible": true` keeps the Harrier alive while targets reach
it. `tools/check_shooting.py` matches each logged explosion to the object
that was shot. See `levels/test_shoot.json`:

```bash
tools/leveltest.sh levels/test_shoot.json "1,11,36,61,86,111,131,156,186,211,225"
```

`probe_harrier` positions are held every frame, so mouse input can't move
the Harrier during a test.

Debug aids in the probe: `PROBE_RAW=N` prints the raw scenery slots for
each step up to N, and `PROBE_WATCH=lo-hi` logs the code address of every
write to that range of `ObjArray` (that is how the enemy loop bug was
found). On timeout the probe prints the CPU state, any bad `TABLE_ROUT`
entries and `Print_Shape`'s working variables.

Objects whose sprite would start past either screen edge are skipped by
the engine and reported as "off screen". Sprites that overhang the left or
right edge write into bytes that `TSBScreen` never copies to the display,
so the sidebar stays intact.
