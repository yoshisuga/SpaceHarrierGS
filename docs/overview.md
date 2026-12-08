# Space Harrier GS — Engine Technical Reference

All code is in `App.Main.s` unless noted. Other docs:

| Doc | Covers |
|---|---|
| [graphics-engine.md](graphics-engine.md) | Rendering: shadow RAM, compiled sprites, checkerboard, dirty rows |
| [level-format.md](level-format.md) | Level JSON and `.LVL`: events, paths, waves, bosses, collisions, tests |
| [sprites.md](sprites.md) | Per-level enemy and scenery sets, the sprite importer and tool, `.SPR` |
| [editor.md](editor.md) | The web level editor and `tools/levelsim.py` |
| [text.md](text.md) | The font, `text` events and `DrawText` |
| [backdrops.md](backdrops.md) | The band above the horizon: mountains and the level's own |

---

## 1. Memory Map

The game claims banks `$40`-`$57` from GS/OS (`ClaimMemory`), so it needs
RAM through bank `$57` (about 5.6 MB). It is tested with 8 MB, where
banks `$58`-`$7F` are still free; the optional sound effects use
`$58`-`$5A` (docs/sound.md).

| Address | Contents |
|---|---|
| `$400000` | Backdrops: FTA's mountains (`MOUNT`), then the level's at `$402000`.. `$40C000`, 8 KB apart (docs/backdrops.md) |
| `$40F000` | `FONT.BIN` (2 KB, optional; docs/text.md) |
| `$410000`-`$41FFFF` | FTA shape data: explosion, shots, digits, shadow, `DIVERS`, `SHAPE.RUN` (Harrier) |
| `$425000`-`$43BFFF` | Dragon `FACE`, `MID`, `BACK` shapes; `SIDEBAR` (`$430000`); enemy bullet shapes (`$432000`) |
| `$438000` | `LEVEL_BASE`: the level file `LEVELS/L1.LVL` (max 32 KB) |
| `$440000`, `$450000` | FTA's music files at load time (temporary; overwritten; not played) |
| `$44F100` | `TABLE_ROUT`: JML dispatch table, 448 entries x 4 bytes |
| `$450000` | `Damier_Rout` / `TSB_Rout`: FTA's compiled checkerboard (no longer called: see `$550000`); `$45FF00` SCB buffer |
| `$460000` | `Clear_Rout`: compiled screen clear |
| `$470000` | `Man_Rout`: compiled Harrier (19 frames) |
| `$480000` | `Mountain_Rout` |
| `$490000` | `ROUT0`: explosion, player shot, shadow |
| `$4A0000` | `TITLE.BIN`: the title font (18 KB, optional; docs/text.md). Bank `$4A` was the old `ROUT1` |
| `$4B0000` | Enemy slots 0-1 built code (32 KB each) |
| `$4C0000` | `Chiffre_Rout`: digits |
| `$4D0000` | `IMAGE`: 8 pre-computed checkerboard frames (`Checkerboard.s`; never put code here) |
| `$4E0000` | `ROUT5`: enemy bullets (fireball) |
| `$4F0000` | `ROUT3`: dragon face |
| `$500000` | `ROUT4`: dragon mid + back |
| `$510000` | `SPR_BUF`: 4 x 16 KB `.SPR` load buffers |
| `$520000` | Enemy slots 2-3 built code |
| `$530000`, `$540000` | Scenery slots 0-1, 2-3 built code |
| `$550000`-`$57FFFF` | `BuildDamier`'s checkerboard routines, one per scroll position, 20 KB apart (`DmrAddr`) |

### SHR Screen (`$E12000`)

```
160 bytes per row, 200 rows
  Bytes 0-127:   play area (256 pixels, 4 bpp)
  Bytes 128-159: sidebar
SCB ($E19D00): palette per scanline (sky gradient, ground banding)
Palettes ($E19E00): 16 x 16 colours
```

Drawing goes to the shadow buffer at `$012000` with shadowing off; only
the rows that changed are copied to the display (graphics-engine.md,
"Dirty-Row Clear and Copy").

---

## 2. Startup

The border colour shows the stage (`SetBorder`, which keeps the clock-chip
bits of `$C034`):

1. `ClaimMemory`, `SHR_Init`, `SetupLoadPalette`
2. Border 1: `LoadAssets` loads every file in `AssetTbl`; `FontCheck`
3. Border 2: `ENTER` (Checkerboard.s) pre-computes the checkerboard frames
4. Border 3: `CompileSprites` builds the fixed sprites (Harrier, mountain,
   explosion, shots, dragon, bullets)
5. Border 4: `SetupPalettes`
6. Border 5: Harrier state, `InitObjects` (calls `InitLevel`, which runs
   `LoadSets` to load and build the level's enemy and scenery sprites),
   mouse, screen clear, sidebar
7. Game loop

---

## 3. Game Loop

| Step | Routine | What it does |
|---|---|---|
| 1 | `HandleInput` | Keyboard and mouse: `HarrierRow` / `HarrierCol`, fire |
| 2 | `UpdateHorizon` | Horizon row from the Harrier's height |
| 3 | `Shape_Action` | `RunLevel` (distance, level events), `AmbientSpawn`, scenery and enemy movement (`WaveEnemy`, paths), `BossUpdate`, enemy bullets, `CheckCollisions` |
| 4 | `Tir_Action` | Player shots |
| 5 | Scroll | Lateral (`V_X` shifts the camera and every object) and forward (`Coordonnee_Y`) |
| 6 | Clear | `ClearRows` / `ClearSpan`: only rows drawn last frame |
| 7 | SCBs | `SetupDamierSCB`, `SetupSkySCB` |
| 8 | Backdrop | Checkerboard (`BuildDamier`'s routine for the scroll position), `Mountain_Rout` |
| 9 | `Print_Shape` | Objects back to front, player collision checks |
| 10 | Harrier | Self-modified `JSL TABLE_ROUT+4` for the current frame |
| 11 | Overlays | `UpdateFPS` (F toggles), `UpdateText` (level messages) |
| 12 | `FrameCap`, `WaitVBL`, copy | `SkyBand` (sky band, per 8-row group), `CopyLower` (rows, or only drawn-over columns when the ground is still) |

---

## 4. Object System

```
OBJ_SIZE    = 8 bytes per slot, MAX_OBJECTS = 28

Offset  Field          Description
0       S_Coor_Hori    horizontal world position (centre)
2       S_Profondeur   depth 0 (nearest) .. 15 (horizon), $FFFF = free
4       S_Nature       low byte: type; high byte: speed (enemies)
6       S_Altitude     altitude 0-255 (explosions: timer)
```

`ObjZ` holds each object's fine depth (Z units, depth = Z >> 4).

| Slots | Use |
|---|---|
| 0-7 | Scenery (`SCENERY_END`) |
| 8-15 | Enemies and boss segments (`ENEMY_START`) |
| 16-19 | Player shots (`BULLET_START`) |
| 20-27 | Enemy bullets (`EBULLET_START`) |

### Natures and ShapeInfo

`ShapeInfo` (6 bytes per entry: base shape, numAnim*256 + depths, anim
speed) and `ObjFlags` are indexed the same way: natures 0-2 are entries
0-2, `$81`+ are entry nature - `$81` + 3.

| Nature | Entry | Type |
|---|---|---|
| 0, 1, 2, `$8B` | 0, 1, 2, 13 | Scenery slots 0-3 (filled by `LoadSets`) |
| `$81` | 3 | Player shot |
| `$82` | 4 | Explosion |
| `$83`, `$84`, `$85`, `$8A` | 5, 6, 7, 12 | Enemy slots 0-3 (filled by `LoadSets`) |
| `$86` | 8 | Enemy bullet (spins at the 6 nearest depths) |
| `$87`, `$88`, `$89` | 9, 10, 11 | Dragon head, body, body (back view) |

### Shape numbers (`TABLE_ROUT` entries)

| Entries | Shapes |
|---|---|
| 0 | Checkerboard |
| 1-19 | Harrier |
| 20-23 | Mountain, clear |
| 40-50, 51-61, 70-77 | Explosion, player shot, shadow |
| 156-171, 172-186, 187-202 | Dragon face, mid, back |
| 203-247 | Enemy bullets |
| 256-319 | Scenery slots, 16 each |
| 320-447 | Enemy slots, 32 each |

Unused numbers in between are left from FTA's fixed layout.

---

## 5. Levels

Everything that appears is driven by the level file: scenery (`place`,
`ambient`), waves and formations on paths, speed, colour themes, the
dragon boss, `wait_boss`, `text`, `backdrop`, `loop` / `end`. Events trigger on distance
(`LevelStep`, advanced by `ScrollSpeed`), not frames. See
[level-format.md](level-format.md). The sprites for each level's enemy and
scenery types are loaded and built at level start (`LoadSets`,
[sprites.md](sprites.md)).

## 6. Boss

The `boss` event spawns the dragon: the head flies a path like a wave
enemy; the body segments follow pre-computed positions from the level
file (`BossUpdate`) so the dragon stays one connected piece.
`BossHealth` counts hits; `BossActive` is set while it lives
(`wait_boss` waits on it). Colours can change with damage. Details in
level-format.md, "Bosses".

## 7. Collisions

Player hits and shots use real sprite boxes (`Shape_Largeur` x
`Shape_Hauteur`), with behaviour from `ObjFlags` (`OF_SOLID`, `OF_SHOOT`,
`OF_TALL`, `OF_FLY`, `OF_INDESTR`). See level-format.md, "Collisions".

---

## 8. Enemy Bullets

Enemy bullets use **screen-space tracking** to avoid perspective jitter. Instead of storing a world-space velocity, each bullet stores:

- `EBulletScrX[slot]` — accumulated screen-space horizontal offset (signed)
- `EBulletScrDX[slot]` — screen-space horizontal velocity per frame
- `EBulletDAlt[slot]` — altitude velocity per frame
- `EBulletTimer[slot]` — frames until next depth advance

Each frame:
1. Advance screen offset: `EBulletScrX += EBulletScrDX`
2. Convert screen offset to world X: `worldX = Coordonnee_X + |scrX| × EBInvDecal[depth] / 256`
3. Overwrite `S_Coor_Hori` with computed world X

This approach recomputes world position from screen offset every frame, so depth changes can't cause the accumulated world offset to "jump" when rescaled by perspective.

`EBInvDecal` table: reciprocal of `Decalage_Y[depth]`, scaled by 4096. Used with `MULTI` (8×8→16 multiply) for the conversion.

Enemies fire on the path frames that set the fire flag (`fire` and
`bursts` in a level, docs/level-format.md). `TestEnemyBullet`, a fixed
burst aimed at the player, only runs with `DEMO_MODE` set.

---

## 9. Projection — `Print_Shape`

Depth-sorted rendering: iterates depths 15→0. For each depth, draws all objects at that depth.

### Horizontal Projection

```
delta       = object_world_x - Coordonnee_X    (signed)
abs_delta   = |delta|, clamped to 255
projected   = abs_delta × Decalage_Y[depth] / 16
screen_col  = (delta < 0 ? -projected : projected) + $40
```

Bounds: accept `$FFE0–$FFFF` (partial left edge) and `$0000–$007F` (play area + right edge).

### Vertical Projection

```
alt_offset  = altitude × Decalage_Y[depth] / 32
screen_row  = Ligne_Damier + Decalage_Y[depth] - Shape_Hauteur[shape] - alt_offset
```

Flying enemies get a minimum altitude offset of 12 to prevent horizon crush.

### Perspective Table — `Decalage_Y`

```
Depth:  0   1   2   3   4   5   6   7   8   9  10  11  12  13  14  15
Scale: 56  44  34  28  22  18  14  12  10   8   6   5   4   3   2   1
```

Controls both horizontal spread AND vertical placement.

With per-depth animation (`ShapeInfo` numAnim = `$80` + n), depth d < n
draws base + 4d + pose and farther depths base + 3n + d; otherwise the 4
poses play at depth 0 or while the path holds the enemy `open`.

---

## 10. Harrier Sprite

19 compiled frames (`TABLE_ROUT` entries 1-19), each 48 rows x 16 bytes:

- 0-7: running (every 4 VBLs)
- 8-12: stumble / hit
- 13-17: death tumble
- 18: recovery

Position: `TBA[HarrierRow] + HarrierCol`.

---

## 11. Key Variables

| Variable | Description |
|---|---|
| `HarrierRow`, `HarrierCol` | Harrier position (row, byte column) |
| `Shape_Man` | Harrier frame (0-18) |
| `Coordonnee_X` | Camera world X |
| `Coordonnee_Y` | Ground scroll phase |
| `Ligne_Damier` | Horizon row |
| `ScrollSpeed` | Forward speed (Z units per frame; 16 = normal) |
| `LevelStep` | Distance travelled (event timeline) |
| `CurrentStage` | Colour theme |
| `BossActive`, `BossHealth` | Boss alive, hits left |
| `PlayerDead`, `Invincible` | Death sequence, invincibility frames |
| `FrameTimer` | Frame counter (animation) |
| `DirtyTop`, `SkyL`, `SkyR` | Rows / sky columns drawn this frame (copy to screen) |
| `GrpL`, `GrpR` | Columns drawn this frame per 8-row group (`MarkGrp`; `CopyLower` on still ground) |
| `MyDirectPage` | OS-assigned direct page |

---

## 12. Development

### Build and test

```bash
./build.sh                  # assemble, pack sprites, font, levels; update SpaceHarrier.2mg
tools/leveltest.sh levels/demo_showcase.json   # run a level in MAME, checked
tools/runtests.sh           # every levels/test_*.json
```

`build.sh` assembles with `./Merlin32-1.1`, packs `sprites/*.json` into
`build/SPR/*.SPR` (`tools/sprites.py build`), converts the font
(`tools/font.py`), compiles `levels/level1.json`, and writes everything to
the ProDOS image with `./cadius`. FTA's original assets come from
`$HOME/Downloads/SpaceHarrierGSSource/Space.Harrier/` (not in git).

`tools/leveltest.sh` and `tools/play.sh level.json` (no MAME run, no
checks: a few seconds) build `test/test.hdv` (System 6 with the game as
`SYSTEM/Start` and that level as `LEVELS/L1.LVL`). To play it in MAME
(always windowed):

```bash
./appulator apple2gs -window -nomaximize -nodebug -ramsize 8M -sl7 cffa2 -hard1 test/test.hdv
```

### Profiling

```bash
tools/play.sh levels/demo_showcase.json
tools/profile.sh 15 test/play.2mg 250    # seconds, disk, start at LevelStep
```

The game moves everything a fixed amount per frame, so its speed follows
the frame rate. `FrameCap` (before `WaitVBL`) holds it to at most one
frame per `FrameTicks` system ticks (60 Hz `GetTick`): 3 = 20 frames/s
(4, 15 frames/s, until the sky band copy got cheaper).
Raise it to slow the game down, lower it to speed it up; scenes too busy
to reach the cap are unaffected.

`tools/profile.sh` lifts the cap (`FrameTicks` = 0; `PROFILE_CAP=1`
keeps it) and runs the game in MAME. It prints the frame rate (game
frames counted from `_fpsFrames`) and a table of memory accesses per
routine. The level advances with time, not frames, so its step rate is
no frame rate (the level tests' probe counts frames by a write tap on
`AnimClock`, for the same reason). Access counts are not time: a write to the shadowed
screen (`TSBRows`, `TSBSpan`) costs a 1 MHz cycle, so the copy to the
display takes far more of each frame than its share of accesses suggests.

### 65816 / Merlin32 Pitfalls

**STA dp,Y does not exist.** The 65816 has `STA dp,X` but no `STA dp,Y`. Merlin32 silently assembles `sta $00,y` as `STA abs,Y` ($99), which stores to `DBR:$0000+Y` — the start of the data bank, NOT `DP+Y`. FTA's original code worked because ProDOS 8 sets DP=$0000, making absolute $0000+Y identical to DP+Y. Under GS/OS, DP is assigned by the OS (not $0000), so this silently corrupts memory. **Always use X for DP-indexed stores.**

**Merlin32 MX tracking is linear, not flow-aware.** Merlin tracks REP/SEP sequentially through the source file, ignoring branches. If a `bne :skip` jumps over a `rep #$20`, Merlin still sees the REP and thinks subsequent code at `:skip` is 16-bit — but the CPU is still 8-bit. This causes wrong operand sizes, misaligning all following instructions. **Fix**: use `mx` directives at branch targets, or do all mode switches before any branches.

**Expression evaluation is left-to-right.** `TABLE_ROUT+1*4` evaluates as `(TABLE_ROUT+1)*4`, not `TABLE_ROUT+4`. Use parentheses or pre-compute offsets. (`adrl $550000+2*DMR_SLOT` once sent `BuildDamier`'s third routine into bank 0 and crashed at startup.)

 — Critical Overlaps to Avoid

**No `long,Y` addressing.** `lda $40F000,y` doesn't exist: the 65816 has
`long,X` and `[dp],Y` only. Copy data to the data bank (as `FontCheck`
does) or index with X.

**No all-zero blocks in game files.** cadius stores a 512-byte block of
zeros as a sparse block, and those read back as the boot block, not
zeros (docs/backdrops.md).

**`$C034` is shared.** Bits 0-3 are the border colour; bits 5-7 drive the
clock chip (battery RAM). Always read-modify-write it (`SetBorder`).

### Asset tools

All in `tools/`, Python 3 + Pillow.

- Sprites: `tools/sprites.py import` (any image to an enemy or scenery
  type) and the web sprite tool, docs/sprites.md.
- Font: `tools/font.py`, docs/text.md.
- Backdrops: `tools/backdrop.py` packs `backdrops/*.png` (512 x 14) and
  draws any packed one or FTA's `MOUNT` as a PNG, docs/backdrops.md.
- FTA shapes: `tools/shp2png.py` / `tools/png2shp.py`,
  `shaperun2png.py` (Harrier frames).

### Known TODOs

- One level per game (`LEVELS/L1.LVL`); no title screen, score, or game over
- Music is one optional song for the whole game (docs/music.md); sound effects play one at a time (docs/sound.md)
- Bank `$4A` and some shape numbers are free for new fixed sprites
