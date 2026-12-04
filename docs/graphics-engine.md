# Space Harrier GS — Graphics Engine

How FTA achieved fast pseudo-3D graphics on the 8 MHz 65816.

## Architecture Overview

The Apple IIgs Super Hi-Res (SHR) screen is 320×200 pixels at 16 colors, stored in auxiliary RAM at `$E12000`. Each scanline is 160 bytes (2 pixels per byte, packed nibbles). Total framebuffer: ~32 KB.

FTA's key insight: **compile sprites into native 65816 code at startup**. Instead of interpreting pixel data each frame, the sprite compiler generates optimized machine code that writes directly to screen memory via direct-page addressing. This eliminates per-pixel branching, transparency checks, and address calculations at runtime.

The rendering pipeline runs with SHR shadow inhibited — all drawing happens invisibly in aux RAM, then a single TSB pass triggers the hardware shadow copy to make the new frame visible. This gives tear-free output without true double-buffering.

## IIgs Display Hardware and Shadow RAM

### The Shadowing Mechanism

The SHR display hardware reads from bank `$E1` — I/O-mapped memory that runs at **1 MHz**. Writing pixels directly to `$E12000` would be painfully slow. But the IIgs provides a **shadow RAM** region in auxiliary bank `$00` at addresses `$2000–$9FFF` that runs at the full **2.8 MHz** bus speed.

When shadowing is enabled, every write to this fast aux RAM region is automatically copied by the hardware to the corresponding `$E1xxxx` display address. Programs never need to touch `$E1` directly — they write to fast RAM and the hardware handles the rest.

This is why the compiled sprites use direct-page writes to aux RAM (`STA dp` with DP set to `$2000+`). Each pixel store runs at 2.8 MHz, nearly 3× faster than writing to the display bank directly.

### Historical Context: Why Shadowing Exists

Shadowing wasn't designed as a performance feature — it was a **backwards compatibility** mechanism. The Apple IIe and IIc stored their video data at `$2000–$5FFF` in main/aux RAM. Thousands of existing programs wrote pixels there directly, including popular software like Print Shop, AppleWorks, and countless games.

When Apple designed the IIgs with its new Super Hi-Res display in I/O bank `$E1`, they faced a problem: all that existing software wrote to `$2000`, not `$E12000`. The shadow hardware bridges this gap — writes to the legacy RAM addresses at `$2000` are automatically mirrored to the new display hardware at `$E12000`. Old software keeps working without modification.

The fact that this gave new programs a fast-RAM proxy for the slow display bank was a happy accident. FTA and the IIgs demo scene realized they could exploit the speed differential and the shadow-inhibit control bits to build a high-performance rendering pipeline:

1. **Inhibit shadowing** — display freezes, no background copies compete for bus time
2. **Draw the entire frame** to fast aux RAM at 2.8 MHz with zero bus contention
3. **Re-enable shadowing** and force-copy the complete frame in one pass

Apple's engineers solved "make Print Shop still work." FTA turned it into a game engine.

### The TSB Trick

**TSB** (Test and Set Bits) is a 65C02/65816 instruction that reads a byte, ORs it with the accumulator, and writes the result back. With A=0, the OR changes nothing — it reads each byte and writes it back identical. But the **write** is what matters: it triggers the shadow hardware to copy that byte from aux RAM to the display bank.

```asm
lda    #0           ; A=0: OR won't change any bits
tsb    $00          ; read byte at DP+0, write it back → triggers shadow copy
tsb    $02          ; same for DP+2
tsb    $04          ; ...64 TSBs per row × 200 rows
```

This is more efficient than loading and storing each byte individually. TSB does the read-modify-write in a single 2-byte instruction. FTA unrolls 64 TSBs per row (covering the 128-byte play area), advances DP to the next row, and repeats for all 200 rows (`TSBScreen`).

The result: after re-enabling shadowing, the entire frame appears on the display in one burst rather than relying on the hardware's natural (slower) refresh cycle.

## Memory Map

| Address       | Contents                              |
|---------------|---------------------------------------|
| `$E12000`     | SHR screen (shadowed: drawn at `$012000`, copied to the display) |
| `$E19D00`     | Scanline Control Bytes (per-row palette) |
| `$E19E00`     | 16 palettes x 16 colours x 2 bytes    |
| `$44F100`     | TABLE_ROUT: JML dispatch table, 448 entries |
| `$450000`-`$480000` | Compiled checkerboard, clear, Harrier, mountain |
| `$4D0000`     | IMAGE: 8 checkerboard scroll frames   |

The full map, including the per-level sprite slot banks, is in
[overview.md](overview.md), "Memory Map".

## Frame Rendering Pipeline

Each frame executes this sequence (the game loop in `App.Main.s`):

### 1. Inhibit SHR Shadowing
```asm
lda    #$1C              ; bits 2,3,4 = inhibit all SHR shadow regions
stal   $E1C035
```
The display freezes on the previous frame. All subsequent writes to aux RAM are invisible until shadowing is re-enabled. With shadowing inhibited, there's also zero bus contention from background shadow copies, giving uncontested 2.8 MHz access to the framebuffer.

### 2. Clear Play Area — `ClearScreen`
Uses the direct-page trick for fast clears: set DP to `$2000` (SHR base), then 64 `STZ dp` instructions per row. Each STZ is a 1-byte opcode + 1-byte operand = fast 16-bit zero-fill.
```asm
lda    #$2000             ; SHR screen base
tcd                       ; DP = first row
; Per row: 64 × STZ covers 128 bytes (play area, not sidebar)
stz    $00
stz    $02
...
stz    $7E
; Advance: DP += $A0 (160 bytes/row, skipping 32-byte sidebar)
```
200 rows × 64 STZs = 12,800 store instructions. At 5 cycles each: ~64,000 cycles ≈ 8 ms.

### 3. Set Up Scanline Control Bytes
Two routines configure per-row palette selection:

- **`SetupDamierSCB`**: Below the horizon, alternates between palette 0 and palette 1 to create the perspective checkerboard color banding. Band widths shrink with distance from the horizon, simulating depth.

- **`SetupSkySCB`**: Above the horizon, assigns gradient palettes per row. Colors `$4` and `$E` (which are the checkerboard colors) are overridden to sky blue in palettes 4–15, so sprites using those palette indices blend with the sky.

### 4. Checkerboard Blit
The horizontal scroll position selects one of 8 pre-computed frames. At startup `BuildDamier` turns each IMAGE frame into its own routine in banks `$55`-`$57` (`DmrAddr`), with the pixels as immediate data: per row, `LDA #value` only where the value changes along the row, `STA dp` for every word, then `TDC / CLC / ADC #$A0 / TCD` to the next row. FTA's compiled `Damier_Rout` (still built, no longer called) read every word with `LDA abs,X` from IMAGE instead.
```asm
lda    Ligne_Damier      ; horizon row
asl
tax
lda    TBA,x
tay                      ; Y = screen address of the horizon row
lda    Coordonnee_X
and    #$0007            ; 8 scroll positions
asl
asl
tax
lda    DmrAddr,x         ; patch the JSL below with this frame's routine
sta    _dmrJsl+1
...
_dmrJsl jsl  $000000
```

### 5. Mountain Parallax
The mountain scrolls at half the ground speed (parallax). Two pre-rendered frames in `Decor_Mountain` provide sub-pixel scrolling. The compiled `Mountain_Rout` uses `LDA abs,X` from the mountain data bank, with X selecting the scroll offset.

### 6. Depth-Sorted Object Rendering — `Print_Shape`
All game objects (trees, rocks, enemies, bullets, boss segments) are rendered back-to-front from depth 15 down to depth 0. One pass over the object table first sorts the slots into a list per depth (`PsCnt`, `PsBase`, `PsList`; slot order within a depth), so the draw loop visits only live objects instead of scanning every slot at each of the 16 depths.

For each object, the shape number is computed data-driven from `ShapeInfo`:
```
nature code → ShapeInfo[index] → baseShape + depth + animation frame
```

Screen position is computed from world coordinates:
```
screen_col = |worldX - cameraX| × Decalage_Y[depth] / 16 + center
screen_row = horizon + Decalage_Y[depth] - sprite_height - altitude_offset
```

Then `Draw_Shape` dispatches to the compiled sprite routine.

### 7. Harrier Sprite
The player character is drawn last (always on top) via a self-modifying JSL:
```asm
jsl    TABLE_ROUT+4       ; operand patched at _DrawMan
```
The JSL target is patched each frame to point to the correct animation frame's TABLE_ROUT entry.

### 8. VBL Sync + Shadow Copy
```asm
jsr    WaitVBL            ; wait for vertical blank
lda    #$00
stal   $E1C035            ; re-enable shadowing
jsr    TSBScreen           ; force shadow copy
```

Re-enables shadowing, then uses the TSB trick (see [The TSB Trick](#the-tsb-trick) above) to force-copy the entire play area from aux RAM to the display in one burst.

## Compiled Sprite Engine — `Create.Sprite.s`

### How It Works

At startup, `CompileSprites` iterates through the fixed shapes (checkerboard, mountain, Harrier, explosion, shots, dragon parts, enemy bullets) and calls `Create_Sprite` for each; at level start `LoadSets` does the same for the level's enemy and scenery sprites (`CompileOneType`, docs/sprites.md). Create_Sprite reads the shape's pixel data and emits native 65816 instructions into a ROUT bank.

**Input** (24-byte parameter table at DP `$00–$17`):
```
$00  ADRL  _RoutAdr    — where to write compiled code
$04  ADRL  _ShapeAdr   — source pixel data (24-bit)
$08  ADRL  _MskAdr     — mask mode selector
$0C  DA    _TblNb      — TABLE_ROUT index (auto-incremented)
$0E  DA    _NbLgn      — rows in sprite
$10  DA    _NbCol      — bytes per row
$12  DA    _Lgn        — fixed row or $FFFF for dynamic
$14  DA    _Col        — column offset
$16  DA    _Pixel      — 0 or 1 for half-pixel shift
```

**Output**: A block of compiled 65816 code in the ROUT bank, plus a JML entry in TABLE_ROUT for dispatch.

### Compilation Process

For each sprite, Create_Sprite generates:

1. **Prologue** (template `Deb_Routine`, `Create.Sprite.s:547`):
   ```asm
   ldal   $E1C068         ; enable RAMRD+RAMWRT
   ora    #$30
   stal   $E1C068
   clc                    ; prepare for ADC in row advance
   ```

2. **Dynamic row setup** (if `_Lgn=$FFFF`): Emits `TYA / TCD` so the caller passes the screen row address in Y, which becomes the direct page.

3. **Per-pixel code** — for each byte (2 pixels) in the sprite:
   - **Transparent pixels**: Skipped entirely — no code emitted. This is the primary speed win.
   - **Opaque pixels**: Emits `LDA #data / STA dp` (load immediate + store to screen).
   - **Partially transparent**: Emits `LDA dp / AND #mask / ORA #data / STA dp` (read screen, mask, merge, write).

4. **Row advance** (template `Advance_Lgn`, `Create.Sprite.s:567`):
   ```asm
   tdc                    ; A = current DP (screen row address)
   adc    #$A0            ; next row = +160 bytes
   tcd                    ; update DP
   ```

5. **Page boundary handling** — `TestZPage` (`Create.Sprite.s:463`): When pixel addresses cross a `$100` boundary, emits `PEA page / PLD` to switch the direct page.

6. **Epilogue** (template `End_Routine`, `Create.Sprite.s:556`):
   ```asm
   lda    #0 / tcd        ; restore DP to page 0
   ldal   $E1C068         ; disable RAMRD+RAMWRT
   and    #$FFCF
   stal   $E1C068
   rtl                    ; return to caller
   ```

### TABLE_ROUT Dispatch

TABLE_ROUT at `$44F100` is an array of 4-byte JML instructions. Each entry is:
```
$5C  addr_lo  addr_hi  bank    ; JML to compiled routine
```

`Draw_Shape` patches a JSL instruction to call into the appropriate TABLE_ROUT entry:
```asm
Draw_Shape
    asl / asl              ; shape# × 4
    clc
    adc    #TABLE_ROUT     ; → entry address
    stal   _dsJSL+1        ; patch JSL operand
    ...
    jsl    TABLE_ROUT      ; patched operand dispatches to correct entry
```
The JSL pushes a return address, then the JML in TABLE_ROUT jumps to the compiled routine, which ends with RTL back to the caller.

### Mask Modes

The `_MskAdr` field selects how transparency is handled:

| Value      | Mode            | Use                         | Behavior |
|------------|-----------------|-----------------------------|----------|
| `$000000`  | No mask         | Opaque fill                 | Direct `LDA # / STA` |
| `$FFFF00`  | Auto-mask       | Object sprites              | Per-nibble transparency via TBL_MSK lookup |
| `$FEFE00`  | Decor restore   | Checkerboard                | Emits `LDA abs,X` to read from IMAGE buffer |
| `$FDFD00`  | Mountain scroll | Mountain backdrop           | Emits `LDA abs,X` with shifted addressing |

**Auto-mask** (`Create.Sprite.s:178`): Uses a 256-byte lookup table (`TBL_MSK`) that maps each byte of shape data to a mask. Each nibble is checked independently — if a nibble is the transparent color, its mask bits are set to preserve the background. The compiled code emits:
```asm
LDA dp        ; read existing screen byte
AND #mask     ; clear pixels where sprite is opaque
ORA #data     ; merge sprite pixels
STA dp        ; write result
```

## Checkerboard Pre-Renderer — `Checkerboard.s`

### Pre-computation

At startup, `ENTER` (`Checkerboard.s:43`) generates 8 frames of perspective-correct checkerboard into the IMAGE buffer at `$4D0000`. Each frame is horizontally offset by one pixel, so during gameplay the horizontal scroll position (0–7) selects which frame to blit.

The perspective algorithm (`TRACE_DAMIER`, `Checkerboard.s:214`) builds stripes from the center of each row outward. Stripe width increases with distance from the horizon (rows farther below = wider stripes). Two colors alternate: palette `$4` (light) and `$E` (dark).

### Runtime Blit

`BuildDamier` (after `CompileSprites`) generates one routine per frame from IMAGE, in 20 KB slots in banks `$55`-`$57` (the largest frame is about 19.6 KB). Y (the horizon row's screen address) sets the direct page for the writes. FTA's `Damier_Rout`, which read IMAGE with `LDA abs,X` (the `$FEFE00` mask mode), is still compiled but no longer called.

Each of 8 frames is `$1E00` bytes (128 bytes × 60 rows). Total IMAGE buffer: 8 × `$1E00` = `$F000` bytes.

### SCB Palette Banding

The checkerboard's depth illusion is enhanced by `SetupDamierSCB`: rows near the horizon use thin alternating palette bands (1–2 scanlines each), while rows farther away use thicker bands. The two palettes have the same 16 colors but swap which is the "light" and "dark" checker color, creating the alternating horizontal stripe effect that simulates perspective.

## Performance Budget

At 2.8 MHz effective (8 MHz / ~2.8 for memory wait states), the IIgs has roughly 46,000 cycles per frame at 60 fps.

| Operation                    | Estimated Cycles | Technique              |
|------------------------------|------------------|------------------------|
| ClearScreen (128 B × 200)   | ~64,000          | STZ dp (unrolled)      |
| Checkerboard blit (60 rows)  | ~30,000          | Compiled LDA abs,X / STA dp |
| Mountain (14 rows)           | ~7,000           | Compiled LDA abs,X / STA dp |
| Object sprites (variable)    | ~20,000–40,000   | Compiled with auto-mask |
| Harrier sprite               | ~5,000           | Compiled with auto-mask |
| TSBScreen (128 B × 200)     | ~64,000          | TSB dp (unrolled)      |
| **Total**                    | **~190,000–210,000** | **~3–4 frames at 60 Hz** |

The game runs at approximately 15–20 fps. Every cycle saved in the compiled sprites matters — skipping transparent pixels entirely (no code emitted) is the single biggest optimization.

## Why It's Fast

1. **No per-pixel interpretation**: Sprites are native code. A 32×48 sprite with 60% transparency compiles to perhaps 300 instructions instead of 1,536 pixel loop iterations.

2. **Direct-page screen writes**: `STA dp` is a 2-byte, 4-cycle instruction. Using DP = screen row address turns screen writes into the fastest possible store.

3. **Unrolled clear/copy**: ClearScreen and TSBScreen are fully unrolled — no loop overhead for the inner 128 bytes per row.

4. **Pre-rendered backgrounds**: The checkerboard perspective is computed once at startup. Runtime just blits from a lookup buffer.

5. **Shadow RAM speed**: All pixel writes go to 2.8 MHz aux RAM, never to the 1 MHz display bank. Shadow inhibit during drawing eliminates bus contention from background copies. (See [IIgs Display Hardware and Shadow RAM](#iigs-display-hardware-and-shadow-ram).)

6. **Minimized transparency overhead**: Auto-mask only emits AND/ORA when needed. Fully opaque bytes skip the read-modify-write and just do `LDA # / STA`. Fully transparent bytes emit nothing at all.

7. **Single dispatch table**: All compiled sprites (checkerboard, mountain, Harrier, 200+ object shapes) share one JML table, so dispatching any shape is the same 3-instruction sequence regardless of type.

## Dirty-Row Clear and Copy (2026-11)

`ClearScreen` and `TSBScreen` used to process all 200 rows every frame,
about two thirds of the fixed per-frame cost. Most of the sky is untouched
most of the time, so the game loop now tracks `DirtyTop`, the highest row
drawn this frame. It starts at the mountain top; `Print_Shape`, the
Harrier and the FPS readout lower it.

- **Clear** (`ClearRows`): only rows `LastDirtyTop .. horizon-1` (sky and
  mountains dirtied last frame) and the rows below the 60-row
  checkerboard. Sky rows above `LastDirtyTop` are still blank in the shadow
  buffer, and the checkerboard overwrites its own rows completely.
- **Copy** (`TSBRows`): only rows `min(DirtyTop, LastDirtyTop) .. 199`.
  Rows above that are identical on the display already. Last frame's
  sprite rows are included because they were cleared this frame.
- The FPS readout redraws itself every frame and only marks its rows dirty
  when the value changes.

### Still ground (`CopyLower`, 2026-12)

Each byte copied to the display costs a 1 MHz cycle, so the copy was about
half of every frame. Below the sky band (mountains, checkerboard, the rows
under it) the copy is `CopyLower`:

- When `Coordonnee_X`, `Ligne_Damier` and `BackdropOfs` are the same as
  last frame (the Harrier in the middle of the screen, where
  `Table_Vitesse` gives no lateral scroll, and the horizon unchanged), the
  mountains and checkerboard drawn this frame are identical to what the
  display shows. Only the columns something was drawn over, this frame or
  last, are copied: per 8-row group (`GRP_N` = 25), the union of
  `GrpL`/`GrpR` and `LastGrpL`/`LastGrpR`, with `TSBSpan`.
- Otherwise (scrolling, horizon change, new backdrop, first frame of a
  level: `GndValid` = 0) every row from the band's end down is copied
  (`TSBRows`).
- Everything drawn into the play area marks its rectangle with `MarkGrp`
  (A = top row, Y = height, `_mgL`/`_mgR` = columns): `Print_Shape`, the
  Harrier, the FPS readout and `UpdateText`. Something drawn without it
  leaves trails on still ground. The Harrier's frames are compiled straight
  from `Man_Tbl`, not by `CompileOneType`, so `Shape_Hauteur` has no height
  for them: it marks a fixed 48 rows.
- `levels/test_ghost.json` turns the camera, stops it and moves the
  Harrier about; `tools/check_ghost.py` fails if anything stays behind
  (outside the Harrier box, a sky row must have one colour and a
  checkerboard row two).

The redraw into the shadow buffer is unchanged (fast RAM); only the copy
shrinks. Showcase in MAME: 15.5 -> 20.3 frames/s with the ground still.

### Sky band per row group (`SkyBand`, 2026-12)

The sky band (rows from the highest sprite down to the mountain top) was
cleared and copied as one rectangle: the union of every sprite's columns
over every band row (`SkyL`/`SkyR`). One enemy high on the left and the
Harrier on the right made it nearly the full width over about 100 rows,
some 8 KB a frame, more than the whole checkerboard. `SkyBand` clears and
copies it per 8-row group instead, on the columns drawn in that group
(the same `GrpL`/`GrpR` that `CopyLower` uses): last frame's when
clearing, this frame's and last's when copying. On the first frame of a
level (`GndValid` = 0) it still uses the single `SkyL`/`SkyR` span.

Timed in MAME on level 1 (frame cap lifted, banner removed):

| | before | after |
|---|---|---|
| sky copy, ms/frame | 21-22 | 6-8 |
| sky clear, ms/frame | 9-10 | 5-6 |
| camera still | 15.8 fps | 20.8 fps |
| steering | 12.3 fps | 17.5 fps |

The frame cap (`FrameCap`) went from 15 to 20 fps with this change. Every
movement is per frame, so the game plays a third faster than at 15; busy
or steering frames that take longer than 50 ms still run slower.

Measured with the FPS readout: 8.5 to about 14.5 fps in MAME. The real
machine measured 7.8-8 before this change, matching MAME.
