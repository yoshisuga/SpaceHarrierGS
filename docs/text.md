# Text: font and DrawText

The engine draws text with an 8x8 pixel font loaded from `FONT.BIN`. At
level start it shows a two-line banner, "WELCOME TO THE FANTASY ZONE!" and
"GET READY!", for 90 frames.

## Font

`build.sh` converts the first `fonts/*/*.otf` (or `.ttf`) it finds:

```
python3 tools/font.py fonts/space-harrier-original/space-harrier-original.otf \
        --out build/FONT.BIN --preview test/font.png
```

`tools/font.py` handles pixel fonts drawn on a square grid, such as
FontStruct fonts. It renders the font large, finds the grid and samples one
point per block, so the bitmap is exact. Characters 32-95 (space to `_`) go
in 8x8 cells. Lowercase draws as uppercase. Characters the font lacks are
blank cells: the current font has no `$ ( ) , / : ; < > @ \ ^ _`.

The current font is "Space Harrier (Original)" by Patrick H. Lauke
(FontStruct), licensed CC BY 3.0. Credit him wherever the game is
distributed. The font files stay out of git, like the other art; without a
font, `build.sh` skips `FONT.BIN` and the game runs with no text.

### `FONT.BIN`

| Offset | Size | |
|---|---|---|
| 0 | 2 | `FN` |
| 2 | 1 | first character (32) |
| 3 | 1 | count (64) |
| 4 | 64 x 32 | per glyph, 8 rows x 4 bytes: one nibble per pixel, `$F` = ink, `0` = clear |

## Engine

`LoadAssets` loads `FONT.BIN` to `$40F000` (bank `$40`, after the mountain
data). `FontCheck` checks the `FN` magic, copies the 2 KB of glyphs to
`FontData` in the code's data bank and sets `FontOk`. A missing file leaves
`FontOk` at 0 and `DrawText` draws nothing.

**`DrawText`:** X = screen byte offset into the shadow buffer
(`row * 160 + byte column`), Y = address of a zero-terminated string in the
data bank, `_txCol` = colour nibble repeated (`$FFFF` = colour 15). Text can
go anywhere on the screen, at 2-pixel (1-byte) horizontal steps and any row.
Each character takes 4 bytes (8 pixels). Only the glyph's ink pixels
change, so text draws over sprites and sky. With `_txErase` = 1 it fills
every pixel of each cell with `_txCol` instead (0 = sky).

The play area is redrawn every frame, so text in it has to be drawn every
frame too, after `Print_Shape` and the Harrier and before `WaitVBL`. Its
rows must also be marked for copying to the screen: lower `DirtyTop` to the
text's top row and widen `SkyL` / `SkyR` to its columns, the way
`UpdateBanner` does.

**Banner:** `InitLevel` sets `BannerTimer` to `BANNER_FRAMES` (90).
`UpdateBanner` draws `BannerText` (row `BANNER_ROW`, centred in the
256-pixel play area) and `BannerText2` 12 rows below it every frame. On the
last frame it erases both lines to sky colour 0.
