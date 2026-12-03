# Text: font, text events and DrawText

Levels show text with the `text` event, in an 8x8 pixel font loaded from
`FONT.BIN`. Unless a level says otherwise, it opens with "WELCOME TO THE
FANTASY ZONE!" and "GET READY!" for 90 frames.

## In a level

```json
{ "dist": 300, "op": "text", "text": "Boss ahead!", "row": 60, "frames": 120 }
```

| Field | Default | |
|---|---|---|
| `text` | | Up to 32 characters: space to `_` and letters (lowercase shows as uppercase). `""` clears the row |
| `row` | 40 | Screen row of the text's top, 0-192 (the horizon is near row 139) |
| `x` | `"center"` | Left edge in pixels, 0-255 (even), or `"center"`: centred in the 256-pixel play area |
| `colour` | 15 | Palette index 0-15. The colour comes from that row's palette: 15 is white in the sky, 9 yellow |
| `frames` | 90 | How many frames it shows; 0 = until a `text` on the same row replaces or clears it |

- Up to 4 messages at once. A `text` on a row that already has one
  replaces it; with 4 on screen a new one is dropped.
- Text can go anywhere in the play area: sky, mountains, ground. It draws
  over sprites and the Harrier.
- The default banner is two `text` events at distance 0 that the compiler
  adds. `"banner": false` in the level turns it off, and so does any
  `text` event of the level's own at distance 0. Levels that `loop` show
  it again on every pass.

The editor preview draws the text with the real font (after `./build.sh`
has made `build/FONT.BIN`). `levels/test_text.json` tests it in MAME
(`tools/check_text.py`: each message's pixels shown or absent in every
snapshot as the simulator says).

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
text's top row, widen `SkyL` / `SkyR` to its columns and mark its
rectangle with `MarkGrp` (for still ground, docs/graphics-engine.md), the
way `UpdateText` does.

**Messages:** `LevelText` (TEXT event, opcode 10) fills one of
`MSG_MAX` (4) entries: `MsgTimer` (frames left; `$FFFF` = stays), `MsgOff`
(screen offset), `MsgColr`, `MsgRow`, `MsgL` / `MsgR` (byte columns) and
the string, copied to `MsgText`. `UpdateText` draws each active entry
every frame, marks its cells dirty and counts its frames down. Nothing is
ever erased: the frame after a message stops, the usual clear of last
frame's dirty rows and columns removes it.

TEXT event binary: row, byte column, colour, pad, frames (word, 0 =
stays), then the text and a zero byte, padded to an even length.
