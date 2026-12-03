# Sound effects

Short sounds play over the music through NinjaTracker+'s `NTPstreamsound`
(docs/music.md). They are optional: no `SFX.BIN` on the disk, no effects.

## Adding sounds

Put WAVs in `sfx/`, named after the sound they replace:

| ID | File | Played |
|---|---|---|
| 0 | `ready.wav` | at level start (`InitObjects`) |
| 1 | `shot.wav` | the Harrier fires (`Tir_Action`) |
| 2 | `explode.wav` | a shot destroys an enemy or scenery (`CheckCollisions`) |
| 3 | `hit.wav` | a shot hits the boss's head (it loses health) |
| 4 | `scream.wav` | the Harrier is hit (not while invincible) |
| 5 | `deflect.wav` | a shot glances off something that can't be hurt (towers and other indestructible scenery, the dragon's body, a shielded enemy) |

`./build.sh` and `tools/play.sh` pack them into `/s/SFX.BIN` with
`tools/sfx.py` whenever `sfx/` has WAVs. `sfx/` is in `.gitignore`, like
`music/`: the sounds stay on your own disks, and `NO_EXTRAS=1` (for
`build.sh` and `tools/play.sh`) leaves both out.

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
The whole file can use 3 banks (192 KB, about 14 s of sound in all); one
sound can be up to about 4.9 s.

## SFX.BIN

`"SFX1"`, a count word, then per sound ID: offset (long, from the file's
start; 0 length = no sound), length (long), DOC frequency (word); then the
samples. Each sound is followed by 768 bytes of silence (value 128), 512 of
them counted in its length: the player stops a stream when its read
pointer passes the end, while the last 512 bytes are still in the buffer,
and its last copy reads 256 bytes past that.

The player copies with a 16-bit index inside one bank, so no sound (with
its padding) may cross a 64 KB boundary of the file. The game loads the
file at the start of a bank, so file boundaries are memory boundaries;
`tools/sfx.py` moves a sound that would cross one to the next bank and
leaves the gap unused. `sfx.py list` shows each sound's offset.

## In the game

- `LoadSfx` (after `LoadMusic`) reads `SFX.BIN` to `SFX_BASE` =
  `$580000` (banks `$58`-`$5A`, free on an 8 MB machine), into a locked
  handle at that address (`$C002`), checks the magic and keeps the count.
  `SfxOn` says whether it loaded. (A handle placed anywhere once landed in
  bank `$01` at `$0800`, where the game's screen drawing overwrote the
  sound from `$2000` up.)
- `PlaySfx` (A = ID, `SFX_*` equates) fills `_sfxReq` and calls
  `NTPstreamsound`. It sets its own data bank, so it can be called from
  anywhere. It does nothing without `SFX.BIN`, without the sound, or
  without a song playing: streaming runs from the player's interrupt,
  which only `NTPprepare` installs.
- Oscillator 28 drives the stream (its interrupt every 256 samples copies
  the next 256 bytes), 29 and 30 play it left and right at full volume.
  The 512-byte stream buffer is sound RAM `$FE00`-`$FFFF`: songs whose
  samples reach that far would collide with it.
- One stream at a time, with priorities (`SfxPri`): a sound still playing
  is cut off only by one of the same or higher priority. `ready` and
  `scream` are 3, `explode` and `hit` 2, `shot` and `deflect` 1, so shots
  never cut off the intro voice or an explosion. `PlaySfx` estimates when
  a sound ends from its length (`SfxEndTick`, in GetTick ticks).

Tested in MAME by recording the audio (`-wavwrite`): a test sound of ten
0.1 s segments alternating 2 kHz and 3.2 kHz plays all ten at the right
length and pitch over the music, then stops, also from bank 2 of a
185 KB `SFX.BIN`. With distinct test tones per sound, `test_shoot` (run
with `LT_ADD` for the music and sounds and `MAME_EXTRA="-wavwrite …"`)
records a shot sound for each fire press, an explosion for each object
destroyed and the deflect sound off the indestructible tree.
