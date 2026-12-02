# Backdrops

The backdrop is the 14-row band drawn just above the horizon, which
scrolls at half the ground's speed as the player turns. FTA's mountains
are backdrop 0. A level can switch between them and up to 6 backdrops of
its own with the `backdrop` event.

## In a level

```json
"backdrop": "city",
"events": [ { "dist": 400, "op": "backdrop", "name": "forest" },
            { "dist": 900, "op": "backdrop", "name": "mountains" } ]
```

- `name`: `mountains`, or a file `backdrops/<name>.png` (up to 8 letters
  and digits). The compiler collects the level's backdrops in order of
  first use; the engine loads them at level start, so switching costs
  nothing mid-level.
- `"backdrop"` at the top of the level is its starting backdrop (a
  `backdrop` event at distance 0, so a level that `loop`s goes back to it).
- The editor preview shows the backdrop above its horizon.
- `levels/test_backdrop.json` tests it in MAME: `tools/check_backdrop.py`
  compares the band in each snapshot with every backdrop the level can
  show, scrolled to the camera; the one the simulator says is showing
  must match best.

## Drawing one

A backdrop is a **512 x 14** pixel image (or an exact multiple, such as
1024 x 28 at 2x) that wraps around: its right edge meets its left edge.
256 pixels are on screen at a time.

- **Sky:** transparent pixels (or, in an opaque image, the colour of the
  top-left pixel) show the sky gradient.
- **Colours:** every other pixel takes the nearest of the 13 colours that
  are the same on every sky row: palette entries 1-3, 5-13 and 15
  (0, 4 and 14 are the sky there). Bosses with damage colours change
  entries 5, 12 and 13 (greens), so keep green backdrops away from boss
  fights.

`build.sh` packs every `backdrops/*.png` to `/s/BACK/<NAME>.BD` on the disk:

```
python3 tools/backdrop.py pack backdrops/city.png build/BACK/CITY.BD
python3 tools/backdrop.py png build/BACK/CITY.BD city_check.png --scale 3
python3 tools/backdrop.py png ~/Downloads/SpaceHarrierGSSource/Space.Harrier/MOUNT mountains.png
```

`backdrops/city.png` and `backdrops/forest.png` are original examples,
drawn by `tools/demos/backdrops.py`.

## Engine

| | |
|---|---|
| Memory | bank `$40`: backdrop *n* at `$400000 + n * $2000` (0 = FTA's `MOUNT`, 1-6 = the level's), 7 KB each; the font follows at `$40F000` |
| File | FTA's `MOUNT` layout: two frames of 14 rows x 256 bytes (2 pixels per byte), the second shifted one pixel left for odd pixel positions; 7168 bytes |
| Level file | header word at offset 16: offset of the backdrop table (0 = none): count, then GS/OS paths (length word + `BACK/NAME.BD`) |
| Event | BACKDROP (opcode 11, 6 bytes): backdrop number, pad |

`LoadBackdrops` (called by `InitLevel`) zeroes each slot and loads the
level's files; a missing file shows plain sky. The BACKDROP event sets
`BackdropOfs` (backdrop x `$2000`), which the game loop adds to
`Mountain_Rout`'s X. `Mountain_Rout` is compiled code that copies the band
from bank `$40` byte by byte, with no transparency baked in, so any
image in the same layout draws without recompiling.

**Sky is packed as colour 4, not 0.** Both show the sky, but a 512-byte
block of zeros is stored sparse on the disk image, and on this setup
those blocks read back as the boot block instead of zeros (it showed as
noise in the band's top rows). Files the game loads should never contain
an all-zero 512-byte block.

**Still to do:** backdrops are 14 rows tall (the size `Mountain_Rout` is
compiled for, and the dirty-row clear assumes). Taller ones would need a
taller compiled routine.
