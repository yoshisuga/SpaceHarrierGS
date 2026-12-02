# Enemy sprites: per-level sets

Each level picks up to **4 enemy types**. At level start the engine loads
their sprite files from disk and builds (compiles) them into 4 fixed
**enemy slots**. Different levels can use different enemies with no extra
memory; only a short load happens between levels (skipped when the next
level uses the same set).

## In a level

```json
"enemies": ["trident", "ship"],
"events": [ { "dist": 5, "op": "wave", "type": "trident", ... } ]
```

- `enemies`: 1-4 type names from `sprites/*.json`, each once. Slot *i*
  gets the *i*-th name. Without `enemies` the engine's default set is used:
  `ship`, `robot`, `trident`.
- A wave's `type` must be one of the level's `enemies` (the compiler says
  so otherwise).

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
| `source_shp` | where the pixels come from (an FTA `.SHP`, relative to the asset folder `build.sh` uses) |
| `frames` | up to 16: first the animation frames, then one per depth, largest (depth 0) first. `offset` into the pixel data, `rows`, `bytes` per row (2 pixels per byte) |
| `depths` | number of depth sizes; farther depths use the smallest |
| `anim_frames` | frames that animate (ping-pong) at depth 0, or while a path holds it `open`; 0 = none |
| `anim_speed` | animation rate: the frame clock shifted right this many times |
| `flags` | `solid` (kills the player on contact), `shoot` (player shots hit it), `tall` (hits ignore altitude), `fly` (altitude scale floor, keeps it off the horizon) |

`build.sh` packs every type with `tools/sprites.py build` into
`build/SPR/*.SPR` and puts them in `/s/SPR` on the disk.
`python3 tools/sprites.py info build/SPR/SHIP.SPR` shows a packed file.

## `.SPR` file

| Offset | Size | |
|---|---|---|
| 0 | 2 | `SP` |
| 2 | 1 | version (1) |
| 3 | 1 | frame count (1-16) |
| 4 | 1 | depths |
| 5 | 1 | animation frames |
| 6 | 1 | animation speed |
| 7 | 1 | flags (`$01` solid, `$02` shoot, `$04` tall, `$10` fly) |
| 8 | 2 | pixel data offset |
| 10 | 2 | reserved |
| 12 | 6 x n | frame table: offset into the pixel data, rows, bytes per row (words) |
| | | pixel data (FTA shape bytes, colour E transparent) |

Limits: 16 KB per file (its load buffer), 16 frames, and 32 KB of built
sprite code per slot. Built code is roughly 2-3x the pixel data (ship 3.9 KB
-> 7.3 KB, trident 4.7 -> 10.8, robot 7.7 -> 21.3). A slot whose code would
not fit is left empty, and its enemies draw as harmless explosions.

## Engine

| | |
|---|---|
| Natures | slot 0-3: `$83`, `$84`, `$85`, `$8A` (ShapeInfo / ObjFlags entries 5, 6, 7, 12) |
| Shape numbers | slot *i*: `92 + 16i` .. `+15`; dragon Face 156, Mid 172, Back 187; enemy bullets 203-247 |
| Files | bank `$51` (`SPR_BUF`), 16 KB per slot |
| Built code | slots 0-1 bank `$4B` (`$0000`, `$8000`), slots 2-3 bank `$52` |
| Level file | header word at offset 12: offset of the set table (0 = default). Table: count, then per slot a GS/OS path (length word + `SPR/NAME.SPR`), zero padded to 64 bytes |

`LoadEnemySet` (called by `InitLevel`) copies the wanted set, compares it
with the loaded one, and if different loads each file, fills the slot's
ShapeInfo (base, depths, animation) and ObjFlags from the file header, and
builds the frames with `CompileOneType` (which also records each frame's
width and height). The game claims banks `$40`-`$52`.

Tests: `levels/test_enemyset.json` (trident in slot 0, ship in slot 1, no
robot). The MAME probe logs the loaded set (`eslots`: ShapeInfo, ObjFlags,
widths, heights, each slot's code end) and the screenshot checker draws
each enemy's expected box from it.
