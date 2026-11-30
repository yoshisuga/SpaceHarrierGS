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

This is more efficient than loading and storing each byte individually. TSB does the read-modify-write in a single 2-byte instruction. FTA unrolls 64 TSBs per row (covering the 128-byte play area), advances DP to the next row, and repeats for all 200 rows (`TSBScreen`, `App.Main.s:713`).

The result: after re-enabling shadowing, the entire frame appears on the display in one burst rather than relying on the hardware's natural (slower) refresh cycle.

## Memory Map

| Address       | Size   | Contents                              |
|---------------|--------|---------------------------------------|
| `$E12000`     | 32 KB  | SHR screen (aux RAM, shadowed)        |
| `$E19D00`     | 200 B  | Scanline Control Bytes (per-row palette) |
| `$E19E00`     | 512 B  | 16 palettes × 16 colors × 2 bytes    |
| `$400000`     | 4 KB   | Mountain backdrop data (2 frames)     |
| `$410000–42F` | ~128 KB| Shape data (.SHP files)               |
| `$44F100`     | ~836 B | TABLE_ROUT — JML dispatch table       |
| `$450000`     | ~64 KB | Compiled checkerboard routine         |
| `$460000`     | 64 KB  | Compiled clear routine                |
| `$470000`     | 64 KB  | Compiled Harrier sprite (19 frames)   |
| `$480000`     | 64 KB  | Compiled mountain routine             |
| `$490000`     | 64 KB  | ROUT0: Tree+Explo+Tir+Pierre+Ombre   |
| `$4A0000`     | 64 KB  | ROUT1: Buisson+Ship+TirAnim          |
| `$4B0000`     | 64 KB  | ROUT2: Trident+Robot                  |
| `$4C0000`     | 64 KB  | Chiffre (score digits)                |
| `$4D0000`     | 60 KB  | IMAGE — 8 checkerboard scroll frames  |
| `$4F0000`     | 64 KB  | ROUT3: Dragon Face+Der               |
| `$500000`     | 64 KB  | ROUT4: Dragon Mid+Back               |

## Frame Rendering Pipeline

Each frame executes this sequence (`App.Main.s:251–349`):

### 1. Inhibit SHR Shadowing
```asm
lda    #$1C              ; bits 2,3,4 = inhibit all SHR shadow regions
stal   $E1C035
```
The display freezes on the previous frame. All subsequent writes to aux RAM are invisible until shadowing is re-enabled. With shadowing inhibited, there's also zero bus contention from background shadow copies, giving uncontested 2.8 MHz access to the framebuffer.

### 2. Clear Play Area — `ClearScreen` (`App.Main.s:616`)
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

- **`SetupDamierSCB`** (`App.Main.s:850`): Below the horizon, alternates between palette 0 and palette 1 to create the perspective checkerboard color banding. Band widths shrink with distance from the horizon, simulating depth.

- **`SetupSkySCB`** (`App.Main.s:832`): Above the horizon, assigns gradient palettes per row. Colors `$4` and `$E` (which are the checkerboard colors) are overridden to sky blue in palettes 4–15, so sprites using those palette indices blend with the sky.

### 4. Checkerboard Blit (`App.Main.s:267–288`)
The compiled `Damier_Rout` blits a pre-rendered checkerboard from the IMAGE buffer. The horizontal scroll position selects one of 8 pre-computed frames:
```asm
lda    Coordonnee_X
and    #$0007           ; 8 scroll positions
asl
tax
lda    Table_Damier,x   ; IMAGE frame offset
tax                     ; X = source offset in IMAGE bank

lda    Ligne_Damier      ; horizon row
asl
tax
lda    TBA,x             ; screen address of horizon
tay                      ; Y = destination row

lda    #^IMAGE           ; set DBR to IMAGE bank
pha / plb
jsl    Damier_Rout       ; compiled routine reads IMAGE via LDA abs,X
```

### 5. Mountain Parallax (`App.Main.s:294–321`)
The mountain scrolls at half the ground speed (parallax). Two pre-rendered frames in `Decor_Mountain` provide sub-pixel scrolling. The compiled `Mountain_Rout` uses `LDA abs,X` from the mountain data bank, with X selecting the scroll offset.

### 6. Depth-Sorted Object Rendering — `Print_Shape` (`App.Main.s:2676`)
All game objects (trees, rocks, enemies, bullets, boss segments) are rendered back-to-front in a single pass from depth 15 down to depth 0. For each depth level, every object at that depth is rendered.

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

### 7. Harrier Sprite (`App.Main.s:326–337`)
The player character is drawn last (always on top) via a self-modifying JSL:
```asm
jsl    TABLE_ROUT+4       ; operand patched at _DrawMan
```
The JSL target is patched each frame to point to the correct animation frame's TABLE_ROUT entry.

### 8. VBL Sync + Shadow Copy (`App.Main.s:339–349`)
```asm
jsr    WaitVBL            ; wait for vertical blank
lda    #$00
stal   $E1C035            ; re-enable shadowing
jsr    TSBScreen           ; force shadow copy
```

Re-enables shadowing, then uses the TSB trick (see [The TSB Trick](#the-tsb-trick) above) to force-copy the entire play area from aux RAM to the display in one burst.

## Compiled Sprite Engine — `Create.Sprite.s`

### How It Works

At startup, `CompileSprites` (`App.Main.s:3270`) iterates through every shape (checkerboard, mountain, Harrier, trees, rocks, enemies, dragon parts) and calls `Create_Sprite` for each. Create_Sprite reads the shape's pixel data and emits native 65816 instructions into a ROUT bank.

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

`Draw_Shape` (`App.Main.s:2995`) patches a JSL instruction to call into the appropriate TABLE_ROUT entry:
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

The compiled `Damier_Rout` reads from IMAGE using `LDA abs,X` instructions (generated by the `$FEFE00` mask mode). X is the frame offset. Y (passed as the screen row) sets the direct page for writes. This means the checkerboard blit is a single JSL call — all the pixel data comes from the pre-rendered IMAGE buffer.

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

Measured with the FPS readout: 8.5 to about 14.5 fps in MAME. The real
machine measured 7.8-8 before this change, matching MAME.
