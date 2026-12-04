# Music

The game plays NinjaTracker+ songs (`.ntp`), looping: `MUSIC.NTP` from the
level start if the disk has one, and other songs where a level asks for them.
NinjaTracker+ is Jesse Blue's (Ninjaforce) tracker player for the Ensoniq
sound chip; `NTP.Player.s` is its player source (version 1.4), changed
only to assemble as a relocatable segment (`rel`, `dsk ntpseg`, and
`NinjaTrackerPlus ent`) instead of at `$0F0000`.

## Adding a song

Put the song at `music/MUSIC.NTP` and run `./build.sh`; it goes on the disk
as `/s/MUSIC.NTP`. With no file there, `build.sh` removes any old one from the
disk and the game is silent. `music/` is in `.gitignore`: songs are not part
of the repo, so a song made from someone else's music stays on your own disks
(`NO_EXTRAS=1 ./build.sh` builds a disk without `music/` and `sfx/`, to share).

Songs come from MOD files through NinjaTracker+'s converter (`ntpconverter`).
A song must fit the sound chip: its samples share the 64 KB of sound RAM, and
it uses two oscillators per track (oscillator 31 is the player's timer).

## In the game

- `LoadMusic` (after `LoadAssets`): opens `MUSIC.NTP`, reads it whole into a
  locked handle from the Memory Manager (outside the game's banks
  `$40`-`$57` and out of banks `$00`/`$01`/`$E0`/`$E1`, where the game
  draws), then `NTPprepare` (X/Y = address, A = 0: two oscillators per
  track). Any failure (no file, no memory, not an NTP file) leaves the game
  silent. `MusicOn` says whether the song is ready.
- `StartMusic` (in `InitObjects`, when the level starts, after the 10-15 s
  of sprite compiling): `NTPplay` (A = 0: loop), once (`MusicPlaying`).
- `StopMusic` (in `DoQuit`): `NTPstop` silences the song and restores the
  sound interrupt before quitting.
- Every player call is a `JSL` into the jump table at `NinjaTrackerPlus`
  (`+0` prepare, `+3` play, `+6` stop, `+18` get position, `+21` volume,
  `+24` stream a sound) with 16-bit registers, and the player can return with
  8-bit ones: a `REP #$30` follows each call.

## More songs: per level and boss music

A level can switch songs with a `music` event, and a boss can have its own
(docs/level-format.md):

```json
{ "dist": 0,   "op": "music", "name": "level2" },
{ "dist": 900, "op": "boss", "type": "dragon", "path": "p", "music": "boss1" }
```

`"main"` is `MUSIC.NTP`. Any other name is `music/<name>.ntp`, which
`build.sh` and `tools/play.sh` copy to `/s/SONGS/<NAME>.NTP`. A boss's
`music` plays when the boss appears and switches back to `MUSIC.NTP` when it
is shot down.

- `LoadSongs` (once, at the first level start): walks the level's events and
  loads each MUSIC event's song into its own handle (`LoadToHandle`), up to
  `SONG_MAX` = 4 songs with main, and writes the song's slot into the event.
  A song that won't load leaves its events doing nothing.
- `PlaySong` (A = slot): the same song keeps playing; otherwise `NTPstop`,
  `NTPprepare` on the new song, and `NTPplay` from the start. `CurSong` is the
  slot playing (`$FFFF` = none).
- A MUSIC event with flag bit 0 sets `SongBackAtBossKill`; `BossKill` then
  plays slot 0 again.

Sound effects play over the song through the same player (docs/sound.md).

The player runs from the sound interrupt, a few times per frame. Profiling
level 1 with a song playing showed no measurable change in frame rate.

## Build notes

With two segments, Merlin names the listings per segment; `build.sh` renames
the game's to `MAINSEG_Output.txt` (the tools read symbols from it) and drops
the player's. The GS/OS loader no longer puts the game's segment at the start
of a bank, so the MAME tools find it by `SegSelf`, a word in the segment that
holds its own address (relocated by the loader; stale copies don't match).
