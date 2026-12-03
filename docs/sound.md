# Sound effects

Short sounds play over the music through NinjaTracker+'s `NTPstreamsound`
(docs/music.md). They are optional: no `SFX.BIN` on the disk, no effects.

## Adding sounds

Put WAVs in `sfx/`, named after the sound they replace:

| ID | File | Played |
|---|---|---|
| 0 | `ready.wav` | at level start (`InitObjects`) |
| 1 | `shot.wav` | not hooked up yet |
| 2 | `explode.wav` | not hooked up yet |
| 3 | `hit.wav` | not hooked up yet |
| 4 | `scream.wav` | not hooked up yet |

`./build.sh` and `tools/play.sh` pack them into `/s/SFX.BIN` with
`tools/sfx.py` whenever `sfx/` has WAVs. `sfx/` is in `.gitignore`, like
`music/`: the sounds stay on your own disks.

```
python3 tools/sfx.py build sfx -o build/SFX.BIN    # what build.sh runs
python3 tools/sfx.py list build/SFX.BIN            # ID, name, length, size
python3 tools/sfx.py wav build/SFX.BIN ready out.wav   # hear what the IIgs plays
python3 tools/sfx.py testtone out.wav              # a generated test sound
```

Any PCM WAV works (8 or 16 bits, mono or stereo, any rate). Each becomes
8-bit mono at about 13160 Hz (half the sound chip's scan rate, so the
chip's frequency register is a round 256), trimmed of silence and
normalised. Byte 0 stops an Ensoniq oscillator, so samples run 1-255.
The whole file must stay under 64 KB, about 4.9 s of sound in all.

## SFX.BIN

`"SFX1"`, a count word, then per sound ID: offset (long, from the file's
start; 0 length = no sound), length (long), DOC frequency (word); then the
samples. Each sound is followed by 768 bytes of silence (value 128), 512 of
them counted in its length: the player stops a stream when its read
pointer passes the end, while the last 512 bytes are still in the buffer,
and its last copy reads 256 bytes past that.

## In the game

- `LoadSfx` (after `LoadMusic`) reads `SFX.BIN` into a locked handle that
  stays in one bank and out of banks `$00`/`$01`/`$E0`/`$E1` (`$C018`:
  the game draws its screen in bank `$01`, and a handle there got its
  sound overwritten from `$2000` up). It checks the magic and keeps the
  count. `SfxOn` says whether it loaded.
- `PlaySfx` (A = ID, `SFX_*` equates) fills `_sfxReq` and calls
  `NTPstreamsound`. It sets its own data bank, so it can be called from
  anywhere. It does nothing without `SFX.BIN`, without the sound, or
  without a song playing: streaming runs from the player's interrupt,
  which only `NTPprepare` installs.
- Oscillator 28 drives the stream (its interrupt every 256 samples copies
  the next 256 bytes), 29 and 30 play it left and right at full volume.
  The 512-byte stream buffer is sound RAM `$FE00`-`$FFFF`: songs whose
  samples reach that far would collide with it.
- A new sound replaces the one playing (one stream at a time).

Tested in MAME by recording the audio (`-wavwrite`): a test sound of ten
0.1 s segments alternating 2 kHz and 3.2 kHz plays all ten at the right
length and pitch over the music, then stops.
