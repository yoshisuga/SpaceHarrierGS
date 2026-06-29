# Space Harrier GS — Engine Technical Reference

All code in `App.Main.s` unless noted. See also [graphics-engine.md](graphics-engine.md) for deep-dive on the rendering pipeline, shadow RAM, and compiled sprites.

---

## 1. Memory Map

### Expansion RAM Banks

| Address     | Contents |
|-------------|----------|
| `$400000`   | `Decor_Mountain` — mountain bitmap (2 frames, 4 KB) |
| `$410000–42F000` | Shape data: Tree, Explo, Tir, Pierre, Chiffre, Ombre, Buisson, Ship, Trident, Divers, Robot, TirAnim |
| `$425000–42B000` | Shape data: Dragon (Face, Der, Mid, Back) |
| `$430000`   | Sidebar bitmap |
| `$44F100`   | `TABLE_ROUT` — compiled sprite dispatch table (4 bytes × 209 entries) |
| `$450000`   | `Damier_Rout` / `TSB_Rout` — compiled checkerboard blit |
| `$45FF00`   | `Buf_SCB` — SCB buffer |
| `$460000`   | `Clear_Rout` — compiled screen clear |
| `$470000`   | `Man_Rout` — compiled Harrier sprites (19 frames) |
| `$480000`   | `Mountain_Rout` — compiled mountain blit |
| `$490000`   | `ROUT0` — Tree, Explo, Tir, Pierre, Ombre |
| `$4A0000`   | `ROUT1` — Buisson, Ship, TirAnim |
| `$4B0000`   | `ROUT2` — Trident, Robot |
| `$4C0000`   | `Chiffre_Rout` — compiled digit sprites |
| `$4D0000`   | `IMAGE` — 8 pre-computed checkerboard frames ($1E00 each, 60 KB total) |
| `$4F0000`   | `ROUT3` — Dragon Face + Der |
| `$500000`   | `ROUT4` — Dragon Mid + Back |

**Important**: `$4D0000–$4DEFFF` is the IMAGE buffer. Do NOT place compiled sprite banks there.

### SHR Screen (`$E12000`)

```
Row layout: 160 bytes per row, 200 rows
  Bytes 0-127:   Play area (256 pixels, 4bpp packed)
  Bytes 128-159: Sidebar (32 bytes, black)

SCB ($E19D00): Per-scanline palette select
  Sky rows:      Palettes 4-15 (gradient, colors $4/$E overridden to sky blue)
  Ground rows:   Palettes 0-1 alternating (checkerboard banding)

Palettes ($E19E00): 16 palettes × 16 colors × 2 bytes
  Palette 0/1:   Ground (checker colors $4/$E swap between palettes)
  Palettes 4-15: Sky gradient (color 0 varies per palette)
```

---

## 2. Startup Sequence (~line 80)

1. `SHR_Init` — enable SHR 320×200 graphics mode, clear screen
2. `SetupLoadPalette` — set initial palette
3. `LoadAssets` — load all shape files and assets from disk
4. `ENTER` (Checkerboard.s) — pre-compute 8 checkerboard frames into IMAGE buffer
5. `CompileSprites` — compile all shape data into executable sprite routines (~209 shapes)
6. `SetupPalettes` — configure all 16 palettes
7. Initialize Harrier state, clear screen, fill sidebar, pre-seed scenery
8. Enter game loop

---

## 3. Game Loop (~line 165)

Each frame, in order:

| Step | Routine | What it does |
|------|---------|-------------|
| 1 | Input | Poll keyboard + mouse, update HarrierRow/HarrierCol |
| 2 | Lateral scroll | `Table_Vitesse[HarrierCol]` → `V_X` → update `Coordonnee_X` + shift all objects |
| 3 | Forward scroll | Decrement `Coordonnee_Y` (wraps 0→29) |
| 4 | Inhibit shadow | `$E1C035 = $1C` — freeze display on previous frame |
| 5 | `ClearScreen` | Zero 128 bytes/row × 200 rows via DP trick |
| 6 | `SetupDamierSCB` | Perspective-correct palette banding on ground rows |
| 7 | `SetupSkySCB` | Sky gradient palette assignment |
| 8 | Damier blit | `JSL Damier_Rout` — blit checkerboard from IMAGE[Coordonnee_X & 7] |
| 9 | Mountain blit | `JSL Mountain_Rout` — parallax at half Coordonnee_X |
| 10 | `Shape_Action` | Scenery depth advance, enemy movement, path system, boss update, bullet logic |
| 11 | `Print_Shape` | Depth-sorted object rendering (depth 15→0, back to front) |
| 12 | Harrier draw | `JSL TABLE_ROUT+4` — patched to current animation frame |
| 13 | `WaitVBL` | Sync to vertical blank |
| 14 | Re-enable shadow | `$E1C035 = $00`, then `TSBScreen` to force-copy aux→display |

---

## 4. Object System

### Data Structure (~line 1113)

```
OBJ_SIZE     = 8 bytes per slot
MAX_OBJECTS  = 24 slots

Offset  Field           Size  Description
------  --------------  ----  -----------
0       S_Coor_Hori     16b   Horizontal world coordinate
2       S_Profondeur    16b   Depth: 0 (closest) to 15 (farthest), $FFFF = inactive
4       S_Nature        16b   Low byte: type. High byte: speed (enemies)
6       S_Altitude      16b   Low byte: vertical offset. High byte: direction (some types)
```

### Slot Layout

```
Slots  0-7:   Scenery (trees, rocks, bushes)
Slots  8-15:  Enemies (ships, robots, tridents, boss segments)
Slots 16-19:  Player bullets
Slots 20-23:  Enemy bullets (screen-space targeting)
```

Constants: `SCENERY_END=8`, `ENEMY_START=8`, `BULLET_START=16`, `EBULLET_START=20`

### Nature Types

| Value | Type | ShapeInfo idx | TABLE_ROUT entries | Max depth |
|-------|------|---------------|-------------------|-----------|
| 0 | Tree (arbre) | 0 | 24-39 | 15 |
| 1 | Rock (pierre) | 1 | 62-69 | 7 |
| 2 | Bush (buisson) | 2 | 78-91 | 13 |
| $81 | Bullet (tir) | 3 | 51-61 | 10 |
| $82 | Explosion | 4 | 40-50 | 10 |
| $83 | Ship | 5 | 92-106 | 14 |
| $84 | Robot | 6 | 131-145 | 14 |
| $85 | Trident | 7 | 122-130 | 8 (×4 anim) |
| $86 | Enemy bullet | 8 | 107-121 | 14 (6 rot anim) |
| $87 | Dragon head | 9 | 146-161 | 15 (Face sprites) |
| $88 | Dragon body | 10 | 162-177 | 15 (Der sprites) |

Nature→ShapeInfo mapping: low natures (0-2) → index = nature. High natures ($81+) → index = nature - $81 + 3.

S_Nature high byte stores movement speed for enemies (e.g., `$0183` = speed 1, ship nature).

---

## 5. Scenery Spawning (~line 1160)

Slots 0-7 are pre-seeded at startup and respawn when they reach the player.

**Per-slot logic:**
- **Active** (depth ≥ 0): Decrement depth. If depth < 0, respawn at depth 15.
- **Respawn**: Random world-X position relative to `Coordonnee_X`, nature by slot (0-2 = tree, 3-5 = rock, 6-7 = bush).

---

## 6. Enemy Wave System (~line 1580)

`WaveTimer` counts down each frame. When it reaches 0, spawns a formation based on `WaveType`:

| WaveType | Formation | Count | Movement |
|----------|-----------|-------|----------|
| 0 | Ships | 4 | Path-based (`Path_ArcadeShips`), staggered start |
| 1 | Robots | 2 | Legacy depth-indexed (walk straight) |
| 2 | Tridents | 3 | Legacy depth-indexed (triangle formation) |
| 3 | Dragon boss | 6 | Boss system (`SpawnBoss` + ring buffer) |

WaveType cycles 0→1→2→3→0... with `WaveTimer` reset to 90 (~1.5 sec) between waves.

### Path System (~line 1461)

Enemies with a non-zero `PathPtr` use path-based movement instead of legacy curves.

**Path data format:**
```
Byte 0:    numFrames
Byte 1:    loopFrame ($FF = no loop, otherwise frame index to reset to)
Byte 2+:   3 bytes per frame:
             dHori   (signed byte) — horizontal velocity
             dDepth  (signed byte) — depth change
             altitude (unsigned byte) — absolute altitude
```

Each frame: apply dHori to S_Coor_Hori, apply dDepth to S_Profondeur, set S_Altitude = altitude. When frame reaches numFrames, either loop to loopFrame or deactivate.

Per-slot state: `PathPtr[slot]` (path address, 0=legacy), `PathFrame[slot]` (current frame), `LingerTimer[slot]` (pause at depth 0 for animation).

---

## 7. Boss System

### SpawnBoss (~line 2181)

Input: A = pointer to a `BossDef` table.

**BossDef format (12 bytes):**
```
Byte 0:  numSegments (including head)
Byte 1:  headNature
Byte 2:  bodyNature
Byte 3:  health (hits to kill)
Byte 4:  segLag (ring buffer frames between segments)
Byte 5:  startDepth
Bytes 6-7:  pathPtr (looping path for head)
Bytes 8-9:  startX offset from Coordonnee_X
Byte 10: startAlt
Byte 11: pad
```

SpawnBoss clears all enemy slots, clears the ring buffer, spawns head with path, spawns body segments at the same initial position, sets `BossActive = 1`.

### UpdateBoss (~line 2055)

Called each frame after the enemy movement loop. The head moves via the path system (handled in the normal enemy loop). UpdateBoss:

1. Writes the head's current position (X, depth, altitude) into the ring buffer at `BossHistIdx`
2. Advances `BossHistIdx`
3. For each body segment: reads position from `(BossHistIdx - seg × segLag) & 63` in the ring buffer
4. Copies that historical position to the body segment's ObjArray slot

Ring buffer: 64 entries (`BOSS_HIST_SIZE = 64`), stored in `BossHistX[]`, `BossHistD[]`, `BossHistA[]`.

### KillBoss (~line 2133)

When `BossHealth` reaches 0: converts all DRAGON_HEAD/DRAGON_BODY segments to EXPLO_NATURE with a 10-frame timer, clears paths, sets `BossActive = 0`.

### Dragon Definition

```asm
DragonBossDef
    dfb    6                ; 1 head + 5 body segments
    dfb    DRAGON_HEAD      ; $87
    dfb    DRAGON_BODY      ; $88
    dfb    20               ; 20 hits to kill
    dfb    1                ; 1 frame lag between segments
    dfb    5                ; start at depth 5
    da     Path_Dragon      ; figure-8 looping path (48 frames)
    da     0                ; center X
    dfb    $80              ; start altitude
    dfb    0
```

`Path_Dragon`: 48-frame looping path. Figure-8 pattern with depth oscillation (depth 2–7), horizontal weaving, and altitude bobbing.

---

## 8. Collision System

### Bullet-Object Collisions — `CheckCollisions` (~line 1820)

For each active player bullet (slots 16-19), checks against ALL object slots (0-15):

- **Skip**: bullets, explosions, dragon body (indestructible)
- **Depth match**: bullet depth ±1 of target depth
- **Horizontal proximity**: ±16 world units
- **Altitude check**: ±24 (skipped for trees, which are tall)
- **On hit**: Convert target to EXPLO_NATURE, set 10-frame timer in S_Altitude
- **Dragon head**: Decrements `BossHealth` instead; calls `KillBoss` when health = 0

### Player-Enemy Collisions (~line 2900, inside Print_Shape)

Checked during rendering using already-computed screen coordinates:
- Screen column: ±8 bytes
- Screen row: ±40 rows
- Depth: 0-1 only
- Only checks SHIP_NATURE enemies
- Trees: only collide if player is on ground (HarrierRow ≥ 120)

---

## 9. Enemy Bullet System (~line 1724)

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

### Burst Fire — `TestEnemyBullet` (~line 2527)

Spawns `TEBUL_BURST` (4) bullets aimed at the player, `TEBUL_INTERVAL` (2) frames apart, with `TEBUL_COOLDOWN` (60) frame pause between bursts. Targets `HarrierCol` horizontally and `HarrierRow` vertically.

---

## 10. Compiled Sprite Lookup

### TABLE_ROUT Entry Map

| Entries | Type | Count | Notes |
|---------|------|-------|-------|
| 0 | Damier (checkerboard) | 1 | — |
| 1-19 | Man (Harrier frames) | 19 | `(Shape_Man+1) × 4` |
| 20-23 | Mountain + Clear | 4 | — |
| 24-39 | Tree | 16 | 16 depths |
| 40-50 | Explosion | 11 | 11 depths |
| 51-61 | Tir (player shots) | 11 | 11 depths |
| 62-69 | Pierre (rocks) | 8 | 8 depths |
| 70-77 | Ombre (shadows) | 8 | 8 depths |
| 78-91 | Buisson (bushes) | 14 | 14 depths |
| 92-106 | Ship | 15 | 15 depths |
| 107-121 | TirAnim (enemy bullets) | 15 | 6 rotation + 9 static |
| 122-130 | Trident | 9 | 5 depths × ~4 anim + static |
| 131-145 | Robot | 15 | 15 depths |
| 146-161 | Dragon Face | 16 | 16 depths (head) |
| 162-177 | Dragon Der | 16 | 16 depths (body) |
| 178-192 | Dragon Mid | 15 | 15 depths (compiled, not yet wired) |
| 193-208 | Dragon Back | 16 | 16 depths (compiled, not yet wired) |

**Total: 209 compiled shapes.**

### ShapeInfo Table (~line 4139)

6 bytes per entry: `baseShape` (word), `numAnim*256 + maxDepth` (word), `animSpeed` (word).

```
Index  Type        Base  Depths  Anim  Speed
  0    Tree          24     16     0     0
  1    Rock          62      8     0     0
  2    Bush          78     14     0     0
  3    Bullet        51     11     0     0
  4    Explosion     40     11     0     0
  5    Ship          92     15     0     0
  6    Robot        131     15     0     0
  7    Trident      122      5     4     2
  8    EBullet      107     15     6     0    (custom rotation anim)
  9    DrgnHead     146     16     0     0
 10    DrgnBody     162     16     0     0
```

---

## 11. Projection — `Print_Shape` (~line 2676)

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

---

## 12. Harrier Sprite

19 compiled frames (TABLE_ROUT entries 1-19), each 48 rows × 16 bytes (32px wide):

- **Frames 0-7**: Running animation (cycled every 4 VBLs)
- **Frames 8-12**: Stumble/hit reactions
- **Frames 13-17**: Death tumble sequence
- **Frame 18**: Crouch-up recovery pose

Position: `TBA[HarrierRow] + HarrierCol` → Y register for compiled sprite.

---

## 13. Lateral Scrolling

`V_X` shifts `Coordonnee_X` (ground perspective) AND all object `S_Coor_Hori` values. Objects track with the camera — the player must physically dodge, can't scroll away from threats.

`Table_Vitesse`: 7-entry gradual ramp per speed level, matching FTA's proportions. Maps HarrierCol position to lateral scroll speed.

---

## 14. Key Variables

| Variable | Description |
|----------|-------------|
| `HarrierRow` | Harrier Y position (0-184) |
| `HarrierCol` | Harrier X position (byte offset, 0-143) |
| `Shape_Man` | Current Harrier animation frame (0-18) |
| `Coordonnee_X` | World horizontal scroll (16-bit) |
| `Coordonnee_Y` | Ground vertical scroll (0-29, wraps) |
| `Ligne_Damier` | Horizon screen row (130-140) |
| `V_X` | Lateral scroll velocity this frame |
| `WaveTimer` | Frames until next wave spawn |
| `WaveType` | Current wave type (0-3, cycles) |
| `BossActive` | Non-zero = boss fight in progress |
| `BossHealth` | Boss hits remaining |
| `PlayerDead` | Non-zero = death sequence active |
| `HitFlashTimer` | Frames of red border flash remaining |
| `FrameTimer` | Global frame counter (for animation) |
| `MyDirectPage` | OS-assigned DP address |
| `QuitFlag` | Non-zero = exit game loop |

---

## 15. Development Notes

### Build Process

```bash
./build.sh [disk_image]
```

1. Assembles with `./Merlin32-1.1` using macros from `./macros/`
2. Updates binary on ProDOS disk image with `./cadius`
3. Syncs all assets (shapes, music, dragon, sidebar) from `$HOME/Downloads/SpaceHarrierGSSource/Space.Harrier/`
4. Copies disk image to iCloud Drive for MAME pickup

Test with MAME apple2gs (ROM01, 8MB RAM configured).

### 65816 / Merlin32 Pitfalls

**STA dp,Y does not exist.** The 65816 has `STA dp,X` but no `STA dp,Y`. Merlin32 silently assembles `sta $00,y` as `STA abs,Y` ($99), which stores to `DBR:$0000+Y` — the start of the data bank, NOT `DP+Y`. FTA's original code worked because ProDOS 8 sets DP=$0000, making absolute $0000+Y identical to DP+Y. Under GS/OS, DP is assigned by the OS (not $0000), so this silently corrupts memory. **Always use X for DP-indexed stores.**

**Merlin32 MX tracking is linear, not flow-aware.** Merlin tracks REP/SEP sequentially through the source file, ignoring branches. If a `bne :skip` jumps over a `rep #$20`, Merlin still sees the REP and thinks subsequent code at `:skip` is 16-bit — but the CPU is still 8-bit. This causes wrong operand sizes, misaligning all following instructions. **Fix**: use `mx` directives at branch targets, or do all mode switches before any branches.

**Expression evaluation is left-to-right.** `TABLE_ROUT+1*4` evaluates as `(TABLE_ROUT+1)*4`, not `TABLE_ROUT+4`. Use parentheses or pre-compute offsets.

### Memory Layout — Critical Overlaps to Avoid

The IMAGE buffer (8 checkerboard scroll frames) occupies `$4D0000–$4DEFFF`. This was the original location of ROUT3/ROUT4 for dragon sprites, causing total checkerboard corruption. Dragon ROUT banks were moved to `$4F0000` and `$500000`. **Always check `Checkerboard.s` line 37 (`IMAGE equ $4D0000`) before adding new ROUT banks.**

### Asset Editing Pipeline

All tools in `tools/`, require Python 3 + Pillow.

**Sprite round-trip:**
```bash
python3 tools/shp2png.py pierre                              # export to pierre_sprites/
# Edit PNGs in GIMP (16-color palette, magenta #FF00FF = transparent)
python3 tools/png2shp.py pierre pierre_sprites/ PIERRE.SHP   # re-pack
cp PIERRE.SHP "$HOME/Downloads/SpaceHarrierGSSource/Space.Harrier/PIC/"
./build.sh
```

**Mountain round-trip:**
```bash
python3 tools/mount2png.py          # export (1024x28 at 2x, wraps horizontally)
# Edit in GIMP
python3 tools/png2mount.py mount_frame1.png MOUNT
cp MOUNT "$HOME/Downloads/SpaceHarrierGSSource/Space.Harrier/"
./build.sh
```

Available shapes: tree, explo, tir, pierre, ombre, buisson, ship, trident, tiranim.
Other tools: `shaperun2png.py` (Harrier frames), `rotate_bullets.py` (rotated bullet variants).

### Porting Status

| Step | Feature | Status |
|------|---------|--------|
| 1 | Tables + Macros | Done |
| 2 | Compiled Sprite Engine | Done |
| 3 | Scenery + shooting + rocks | Done |
| 4 | Enemy ships with wave formation | Done |
| 5 | Collisions, explosions, death | Done |
| 6 | Enemy bullets (screen-space) | Done |
| 7 | Boss framework + looping paths | Done (dragon visible, figure-8 path) |
| 8 | Level script system | Next |

**Known TODOs:**
- Dragon Mid/Back sprites compiled but not wired to nature codes (only Face/Der used)
- TestEnemyBullet debug code still in place
- Player-enemy collision only checks SHIP_NATURE (not robots/tridents/dragon)
- No scoring system yet
- No level progression or game over screen
