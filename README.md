# Space Harrier GS

This is based on the source code of the FTA Space Harrier demo. Most of the code is re-used but the purpose here is to make a proper port of Space Harrier for the Apple IIGS, with levels, bosses, music and sound. 

The program is now a GS/OS program and should work on a ROM 3 Apple IIGS, which the original demo did not support.

## Requirements

The game uses memory banks `$40`-`$57`, so it needs a IIGS with RAM through bank `$57` (about 5.6 MB); it is developed and tested with 8 MB.

## Development

I've been using Claude Code to build up the program using the FTA implementation as a reference. I'm not an experienced assembly language programmer and I'm defering a lot of the heavy lifting to Claude.

Music: the game plays a NinjaTracker+ song (`music/MUSIC.NTP`, not in the repo) if there is one; see [docs/music.md](docs/music.md). Sound effects come from WAVs in `sfx/` (also not in the repo); see [docs/sound.md](docs/sound.md).

Levels are JSON files compiled for the engine, with a web editor that previews them, and enemy and scenery sprites can be imported from any image. See [docs/overview.md](docs/overview.md) for the engine and the other docs.

## Building

### macOS

The cadius and Merlin32 binaries are in the repo. Run:

```
./build.sh
```

It needs FTA's original assets in `~/Downloads/SpaceHarrierGSSource/Space.Harrier/` and Python 3 with Pillow. A disk image called `SpaceHarrier.2mg` will be created. Use your preferred emulator or mount the disk on a real IIGS, and run System 6, and run the SpaceHarrier program on the disk.

## Credits

- The original Space Harrier IIGS demo by FTA.
- The text font is "Space Harrier (Original)" by Patrick H. Lauke (FontStruct), CC BY 3.0.
