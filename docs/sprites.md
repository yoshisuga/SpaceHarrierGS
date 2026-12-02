# Sprites: per-level enemy and scenery sets

Each level picks up to **4 enemy types** and up to **4 scenery types**
(obstacles: trees, towers...). At level start the engine loads their sprite
files from disk and builds (compiles) them into 4 fixed **enemy slots** and
4 **scenery slots**. Different levels can use different sprites with no
extra memory; only a short load happens between levels (skipped when the
next level uses the same set).

## Sprite tool (web)

```
python3 tools/editor/server.py      # then http://localhost:8765/sprites
```

Drop an image, pick enemy or scenery, set the width, behaviour flags and
colours: every frame the engine will use is shown on sky and ground and in
a game view at every depth, with the file and code size against the slot
limits (red = won't fit). Save writes the same files as
`tools/sprites.py import` (and keeps the image in `sprites/src/`). Picking an
imported type reloads its source image and options for re-importing.

## In a level

```json
"enemies": ["trident", "ship"],
"scenery": ["tower", "tree", "bush"],
"events": [ { "dist": 5, "op": "wave", "type": "trident", ... },
            { "dist": 9, "op": "place", "type": "tower", "x": -30 } ]
```

- `scenery`: 1-4 scenery type names, each once (default `tree`, `rock`,
  `bush`). `place` and `ambient` types must be in it.

- `enemies`: 1-4 type names from `sprites/*.json`, each once. Slot *i*
  gets the *i*-th name. Without `enemies` the engine's default set is used:
  `ship`, `robot`, `trident`.
- A wave's `type` must be one of the level's `enemies` (the compiler says
  so otherwise).

## Importing from an image (command line)

```
python3 tools/sprites.py import drone sprites/src/drone.png --width 64 \
        --anim sprites/src/drone_b.png sprites/src/drone_c.png
```

Takes any image (PNG with transparency, or a solid background: the
top-left pixel's colour, or `--key RRGGBB`), crops it to the art and makes
every size the engine needs:

- **Depth sizes:** `--depths` (default 15) sizes from `--width` pixels at
  depth 0 down, scaled like the engine's perspective (`Decalage_Y`) so the
  enemy keeps its world size at every depth. The height follows the image,
  corrected for the IIgs's taller pixels (or `--height`). Each size is
  shrunk from the original (area average), not from the previous size.
- **Colours:** each pixel goes to the nearest of the 13 sprite-safe palette
  colours (`--colours 1,2,5,...` to limit them). The report lists the
  colours used and what else on screen shares them.
- **Animation:** `--anim` images (with the main image) are spread over the
  engine's 4 animation poses (played 0,1,2,3,3,3,2,1). By default
  (`--anim-depths auto`) every pose is made at each of the nearest depth
  sizes, so the enemy animates while it moves near and far; farther sizes
  are still frames (too small to see a pose change). The importer animates
  as many depths as fit: 32 frames per enemy type (4 x animated depths +
  the still ones) and the slot's 32 KB of code (hexa: width 48, 4 poses at
  the 5 nearest of 15 depths, about 29 KB). `--anim-depths N` sets it;
  `--anim-depths 0` is the trident's way: full-size poses only at depth 0
  or while a path holds the enemy `open`.
  Poses drawn on one canvas are cropped by the box around all of them, so
  they keep their positions. Poses on canvases of different sizes are each
  cropped to their art, scaled like the main image (never stretched) and
  centred, and every frame is made from that common box. Poses cost the
  most code: check the "built code" line.
- **Background:** the top-left pixel's colour is the background. A solid
  line of another colour along an edge (a screenshot's window border) is
  removed too.
- **Output:** `sprites/<name>/00.png`.. one PNG per frame at game size (edit
  them by hand if a small size needs touching up: the packer reads these
  PNGs), `sprites/<name>/preview.png` (every frame at 3x on sky and
  ground) and `sprites/<name>.json`. `--force` replaces an existing type.
  `python3 tools/sprites.py preview <name>` redraws the preview after edits.
- **Size check:** the packed file must fit the 16 KB slot buffer; the
  report estimates the built code (conservatively: the drone's estimate was
  21 KB, it built to 13.9 KB) against the 32 KB slot.

Scenery: `--kind scenery` (16 depth sizes so it appears at the horizon, no
animation, default flags `solid,shoot`), e.g. the placeholder tower:

```
python3 tools/sprites.py import tower sprites/src/tower.png --kind scenery \
        --width 40 --flags solid,shoot,tall,indestructible
```

Height: anything up to about 190 rows fits on screen; the limits are the
16 KB file and 32 KB of built code per slot (the tower at 40 px wide is
147 rows, 8 KB, about 24 KB of code; at 48 px it would be 176 rows and
too much code). Narrower sprites can be taller.

Then add the name to a level's `"enemies"` or `"scenery"` and run `./build.sh`.
`sprites/src/drone*.png` is an original example; `levels/test_import.json`
flies it in MAME.

## Sprite types: `sprites/<name>.json`

```json
{ "name": "trident", "file": "TRIDENT.SPR", "source_shp": "PIC2/TRIDENT.SHP",
  "depths": 5, "anim_frames": 4, "anim_speed": 2,
  "flags": ["solid", "shoot", "fly"],
  "frames": [ { "offset": 0, "rows": 48, "bytes": 32 }, ... ] }
```

| Field | Meaning |
|---|---|
| `file` | the packed file on disk (`/s/SPR/<file>`): up to 8 capitals/digits + `.SPR` |
| `source_frames` | folder under `sprites/` with one PNG per frame (`00.png`...), as written by `import` |
| `source_shp` | or: an FTA `.SHP` (relative to the asset folder `build.sh` uses); `frames` then also give each frame's `offset` |
| `frames` | up to 32 (scenery 16): with `anim_depths` n, the 4 poses of each of the n nearest depths (frame depth x 4 + pose), then one per farther depth; else first the animation frames, then one per depth, largest (depth 0) first. `offset` into the pixel data, `rows`, `bytes` per row (2 pixels per byte) |
| `depths` | number of depth sizes; farther depths use the smallest |
| `anim_frames` | 0 or 4: animation poses (ping-pong 0,1,2,3,3,3,2,1) |
| `anim_depths` | n > 0: the poses exist at the n nearest depths and play there all the time. 0: the 4 poses are full size and play at depth 0, or while a path holds the enemy `open` |
| `anim_speed` | animation rate: the frame clock shifted right this many times |
| `kind` | `enemy` (default) or `scenery` |
| `flags` | `solid` (kills the player on contact), `shoot` (player shots hit it), `tall` (hits ignore altitude), `fly` (altitude scale floor, keeps it off the horizon), `indestructible` (scenery: shots stop on it, never breaks) |

`build.sh` packs every type with `tools/sprites.py build` into
`build/SPR/*.SPR` and puts them in `/s/SPR` on the disk.
`python3 tools/sprites.py info build/SPR/SHIP.SPR` shows a packed file.

## `.SPR` file

| Offset | Size | |
|---|---|---|
| 0 | 2 | `SP` |
| 2 | 1 | version (1) |
| 3 | 1 | frame count (1-32; scenery 1-16) |
| 4 | 1 | depths |
| 5 | 1 | animation frames (4), or `$80` + n: 4 poses at each of the n nearest depths |
| 6 | 1 | animation speed |
| 7 | 1 | flags (`$01` solid, `$02` shoot, `$04` tall, `$10` fly, `$20` indestructible) |
| 8 | 2 | pixel data offset |
| 10 | 2 | reserved |
| 12 | 6 x n | frame table: offset into the pixel data, rows, bytes per row (words) |
| | | pixel data (FTA shape bytes, colour E transparent) |

Limits: 16 KB per file (its load buffer), 32 frames (scenery 16), and 32 KB
of built sprite code per slot. Built code is roughly 2.6x the pixel data (ship 3.9 KB
-> 7.3 KB, trident 4.7 -> 10.8, robot 7.7 -> 21.3). A slot whose code would
not fit is left empty, and its enemies draw as harmless explosions.

## Engine

| | |
|---|---|
| Natures | enemy slots 0-3: `$83`, `$84`, `$85`, `$8A` (ShapeInfo / ObjFlags entries 5, 6, 7, 12); scenery slots 0-3: `0`, `1`, `2`, `$8B` (entries 0, 1, 2, 13) |
| Shape numbers | enemy slot *i*: `320 + 32i` .. `+31`; scenery slot *i*: `256 + 16i` .. `+15`; dragon Face 156, Mid 172, Back 187; enemy bullets 203-247 (448 in all: TABLE_ROUT, Shape_Largeur/Hauteur) |
| Frame choice | `Print_Shape`: with per-depth animation (ShapeInfo numAnim `$80` + n) depth d < n draws base + 4d + pose, farther depths base + 3n + d; otherwise numAnim poses at depth 0 / open, then base + numAnim + d |
| Files | bank `$51` (`SPR_BUF`), 16 KB per slot; the scenery set reuses the same buffers (a file is only needed while its slot is built) |
| Built code | enemy slots 0-1 bank `$4B` (`$0000`, `$8000`), 2-3 bank `$52`; scenery slots 0-1 bank `$53`, 2-3 bank `$54` |
| Level file | header words at offset 12 / 14: offset of the enemy / scenery set table (0 = default). Table: count, then per slot a GS/OS path (length word + `SPR/NAME.SPR`), zero padded to 64 bytes |

`LoadSets` (called by `InitLevel`) loads the enemy set, then the scenery
set; for each it copies the wanted set, compares it
with the loaded one, and if different loads each file, fills the slot's
ShapeInfo (base, depths, animation) and ObjFlags from the file header, and
builds the frames with `CompileOneType` (which also records each frame's
width and height). The game claims banks `$40`-`$54`. Tree, rock and bush
are ordinary scenery files now (`sprites/{tree,rock,bush}.json`, packed
from the FTA files like ship/robot/trident).

Tests: `levels/test_enemyset.json` (trident in slot 0, ship in slot 1, no
robot), `levels/test_scenery.json` (tower, tree, bush, rock in the 4 scenery
slots; the tower survives a shot, the others don't). The MAME probe logs the loaded set (`eslots`: ShapeInfo, ObjFlags,
widths, heights, each slot's code end) and the screenshot checker draws
each enemy's expected box from it.
