# Level editor (step 1: preview)

```
python3 tools/editor/server.py        # then open http://localhost:8765/
```

(or start `level-editor` from `.claude/launch.json`). Local only: the server
listens on 127.0.0.1 and writes nothing but the levels and sprite types you
save. The sprite tool is at http://localhost:8765/sprites (docs/sprites.md).

## What it does

- **Level list:** every `levels/**/*.json`. Pick one to load it into the
  JSON pane; the preview runs straight away.
- **Preview** (Cmd/Ctrl+Enter): compiles the JSON with `tools/levelc.py`
  (errors show in the status line) and plays the compiled bytes in
  `tools/levelsim.py`. What you see is what the engine does with the file
  that goes on the disk.
- **Save** (Cmd/Ctrl+S): compiles first and refuses to save a level that
  doesn't compile.
- **Live:** the preview re-runs 400 ms after you stop typing, on the same
  frame (and keeps playing). While the JSON is broken the status line shows
  the error and the last good preview stays up. The tab title gets a "•"
  while there are unsaved edits.
- **Edit anywhere:** the page watches the level file. Change it in a text
  editor (or have Claude change it) and the preview reloads within a second.
  If the JSON pane has unsaved edits it doesn't overwrite them: the status
  line says the file changed, and Load takes the disk version.
- **Game view:** the 256×200 play area with the IIgs pixel aspect. Every
  object is placed and sized like `Print_Shape` (DecZ4, Decalage_Y, the
  `fly` altitude floor). Enemy types imported as PNG frames
  (`tools/sprites.py import`) draw with their art; everything else draws as
  a box of the engine's exact size for that depth (scenery green and grey,
  dragon orange and red, enemy slots red, yellow, purple and orange). The
  dashed box is the Harrier at the tests' start position.
- **Playback:** play/pause (space), step (←/→, Shift for 10), scrub bar, fps.
  *Trails* shows where each enemy was over the last 60 frames, *labels*
  shows slot numbers.
- **Timeline:** each event marker sits on the frame it fires, and the blue
  bars show how many enemies are on screen. Click or drag to seek.
- **Object table:** the slot, type, x, alt, z, depth and open state of every
  object in this frame ("off" = off screen, not drawn).

## Simulator: `tools/levelsim.py`

```
python3 tools/levelsim.py levels/level1.json            # events per frame
python3 tools/levelsim.py levels/level1.json --at 60    # objects at frame 60
python3 tools/levelsim.py build/LT.LVL --check test/levelprobe.jsonl
```

It mirrors the engine's frame: scenery moves, RunLevel, AmbientSpawn,
WaveEnemy, BossUpdate. It doesn't simulate the player: there are no shots,
hits or deaths, so enemies always fly their whole path. The random numbers
follow the engine's LFSR, so ambient scenery matches until something else in
the game draws from it.

`--check` compares it with a MAME trace frame by frame (enemy slots: type,
x, alt, z, depth) up to the first player hit or explosion.
`tools/leveltest.sh` runs this check on every level with
`"probe_trace": true`, so the preview can't drift from the engine
unnoticed.

The editor JSON may set `"editor_frames"` (default 3000) for how long a
looping level is simulated. The compiler ignores it.

## Next steps

Path designer (drag keyframes on the game view), event timeline editing,
wave/formation editor, boss and colour editor, one-click MAME test.
