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
| 6 | `sight.wav` | each member of a wave with `"sight": true` appears (docs/level-format.md) |
| 7 | `getready.wav` | the Harrier gets back up after being hit |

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
- Three channels mix (`SFX_CH`): oscillators 22-24, 25-27 and 28-30, the
  first of each driving its stream (an interrupt every 256 samples copies
  the next 256 bytes) and the other two playing it left and right, with
  stream buffers at sound RAM `$FA00`, `$FC00` and `$FE00`. A song must
  leave those oscillators and the top 1.5 KB of sound RAM free (songs
  with up to 11 two-oscillator tracks, samples below `$FA00`).
- A new sound takes a free channel; when all three are busy it replaces
  the one playing the least important sound (`SfxPri`), unless that one
  is more important. `ready`, `scream` and `getready` are 3, `explode`,
  `hit` and `sight` 2, `shot` and `deflect` 1. `PlaySfx` estimates when a
  sound ends from its length (`ChEnd`, in GetTick ticks).

Tested in MAME by recording the audio (`-wavwrite`): a test sound of ten
0.1 s segments alternating 2 kHz and 3.2 kHz plays all ten at the right
length and pitch over the music, then stops, also from bank 2 of a
185 KB `SFX.BIN`. With distinct test tones per sound, `test_shoot` (run
with `LT_ADD` for the music and sounds and `MAME_EXTRA="-wavwrite …"`)
records a shot sound for each fire press, an explosion for each object
destroyed and the deflect sound off the indestructible tree; with fire
presses during an explosion, the shots and the explosion are heard
together. A `sight` wave plays `sight` per member, and the Harrier hit in
level 1's first wave plays `getready` when it gets up.

## Switching songs safely (SfxHalt)

`NTPstop` halts only the song's oscillators, then puts the system's sound
interrupt handler back. An effect still streaming on oscillators 22-30 used
to keep looping its last 512-byte buffer (a stuck, repeating sound when the
boss music switched back to the main song), and its next interrupt reached
the system handler: an unclaimed sound interrupt on a real IIgs. `PlaySong`
and `StopMusic` now call `SfxHalt` first: with interrupts off it halts
oscillators 22-31, drains any pending DOC interrupt and frees the effect
channels.
