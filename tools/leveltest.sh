#!/bin/sh
# Level placement test: run a level in MAME (windowed, headless) and check
# every object on screen is where the engine's projection says it should be.
#
# Usage: tools/leveltest.sh levels/test_place.json ["4,8,12,16"]
#        (steps default to the level's "probe_steps")
#
# 1. Compiles the level and puts it on a COPY of SpaceHarrier.2mg as
#    /s/LEVELS/L1.LVL (SpaceHarrier.2mg itself is not changed).
#    Uses the SpaceHarrier binary already on that disk: run ./build.sh
#    first if the code changed.
# 2. Boots it via tools/mame_snap.sh with tools/mame_levelprobe.lua, which
#    snapshots each listed LevelStep and logs the object table shown.
# 3. Runs tools/check_level_shots.py: expected vs actual sprite boxes,
#    annotated images and a report in test/levelcheck/.
# 4. If the level has "expect": "hit"/"miss" on place events, runs
#    tools/check_collisions.py. "probe_harrier" in the JSON moves the
#    Harrier at given steps (test only; the compiler ignores it).
set -e
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
LEVEL="${1:?usage: tools/leveltest.sh level.json [steps]}"
# Steps to screenshot: 2nd argument, else the level's "probe_steps"
STEPS="${2:-$(python3 -c 'import json,sys
print(",".join(str(s) for s in json.load(open(sys.argv[1])).get("probe_steps", [1])))' "$LEVEL")}"
OUT="$ROOT/test"
DISK="$OUT/leveltest.2mg"

mkdir -p "$OUT" build
# Sprite types changed since the game disk was built (re-import): rebuild
# it, or the test would fly the old .SPR files
if [ -n "$(find sprites backdrops -newer SpaceHarrier.2mg -type f 2>/dev/null | head -1)" ]; then
    echo "sprites changed since SpaceHarrier.2mg was built: running ./build.sh"
    ./build.sh >/dev/null
fi
python3 tools/levelc.py "$LEVEL" -o "build/LT.LVL"
cp SpaceHarrier.2mg "$DISK"
mkdir -p build/lt && cp build/LT.LVL "build/lt/L1.LVL#060000"
./cadius CREATEFOLDER "$DISK" /s/LEVELS >/dev/null 2>&1 || true
./cadius DELETEFILE "$DISK" /s/LEVELS/L1.LVL >/dev/null 2>&1 || true
./cadius ADDFILE "$DISK" /s/LEVELS "$ROOT/build/lt/L1.LVL#060000" >/dev/null
# LT_ADD="a/MUSIC.NTP#060000 b/SFX.BIN#060000 SONGS=c/BOSS1.NTP#060000":
# extra files for /s, or for a folder in it with FOLDER= (sound tests)
for e in $LT_ADD; do
    dir=/s; f="$e"
    case "$e" in *=*) dir="/s/${e%%=*}"; f="${e#*=}"
        ./cadius CREATEFOLDER "$DISK" "$dir" >/dev/null 2>&1 || true ;; esac
    ./cadius DELETEFILE "$DISK" "$dir/$(basename "${f%%#*}")" >/dev/null 2>&1 || true
    ./cadius ADDFILE "$DISK" "$dir" "$f" >/dev/null
done

PROBE_SYMS=$(python3 tools/syms.py MAINSEG_Output.txt Decalage_Y SegSelf Shape_Hauteur ShapeInfo ObjFlags EslotEnd \
    ObjArray ObjZ LevelStep Ligne_Damier Coordonnee_X HarrierRow HarrierCol \
    PlayerDead Shape_Largeur _dsJSL _Nbr_Shape _Colonne_Shape _screenRow \
    _Exploreur _Profondeur _siFlags _plTmp FireFlag Invincible CurSong \
    ScrollSpeed CurrentStage LevelFrac LevelEvt LevelEvtOn AmbDensity EnOpen \
    BossHealth BossActive FontOk AnimClock)
# Optional test-only Harrier moves: "probe_harrier": [{"step","col","row"}]
PROBE_HARRIER=$(python3 -c 'import json,sys
d=json.load(open(sys.argv[1]))
moves = d.get("probe_harrier") or [{"step": 0, "col": 60, "row": 140}]   # default: pinned
print(";".join("%d:%d:%d" % (m["step"], m["col"], m["row"]) for m in moves))' "$LEVEL")
# Optional test-only fire presses and invincibility
PROBE_FIRE=$(python3 -c 'import json,sys
print(",".join(str(s) for s in json.load(open(sys.argv[1])).get("probe_fire", [])))' "$LEVEL")
PROBE_INVINCIBLE=$(python3 -c 'import json,sys
print("1" if json.load(open(sys.argv[1])).get("probe_invincible") else "0")' "$LEVEL")
export PROBE_FIRE PROBE_INVINCIBLE
# Optional per-frame trace and run length: "probe_trace": true, "probe_frames": N
PROBE_TRACE=$(python3 -c 'import json,sys
print("1" if json.load(open(sys.argv[1])).get("probe_trace") else "0")' "$LEVEL")
PROBE_FRAMES=$(python3 -c 'import json,sys
print(json.load(open(sys.argv[1])).get("probe_frames", ""))' "$LEVEL")
export PROBE_TRACE PROBE_FRAMES
export PROBE_SYMS PROBE_HARRIER PROBE_STEPS="$STEPS" PROBE_LOG="$OUT/levelprobe.jsonl"
export MAME_LUA="$ROOT/tools/mame_levelprobe.lua"
tools/mame_snap.sh 0 "$DISK"

status=0
python3 tools/check_level_shots.py "$OUT/levelprobe.jsonl" "$OUT/snap/apple2gs" \
    "$OUT/levelcheck" || status=1
# Collision expectations ("expect": "hit"/"miss" on place events)
if grep -q '"expect"' "$LEVEL"; then
    echo
    echo "== Collisions =="
    python3 tools/check_collisions.py "$LEVEL" "$OUT/levelprobe.jsonl" || status=1
fi
# Shooting expectations ("expect_shot": "destroyed"/"survives")
if grep -q '"expect_shot"' "$LEVEL"; then
    echo
    echo "== Shooting =="
    python3 tools/check_shooting.py "$LEVEL" "$OUT/levelprobe.jsonl" || status=1
fi
# Timeline/events check ("check_events": true) and ambient check
if grep -q '"check_events": *true' "$LEVEL"; then
    echo
    echo "== Events =="
    python3 tools/check_events.py "$LEVEL" build/LT.LVL "$OUT/levelprobe.jsonl" \
        "$OUT/snap/apple2gs" || status=1
fi
if grep -q '"check_waves": *true' "$LEVEL"; then
    echo
    echo "== Waves =="
    python3 tools/check_waves.py build/LT.LVL "$OUT/levelprobe.jsonl" "$LEVEL" || status=1
fi
if grep -q '"check_boss": *true' "$LEVEL"; then
    echo
    echo "== Boss =="
    python3 tools/check_boss.py build/LT.LVL "$OUT/levelprobe.jsonl" "$LEVEL" \
        "$OUT/snap/apple2gs" || status=1
fi
if grep -q '"check_backdrop": *true' "$LEVEL"; then
    echo
    echo "== Backdrop =="
    python3 tools/check_backdrop.py "$LEVEL" "$OUT/levelprobe.jsonl" "$OUT/snap/apple2gs" || status=1
fi
if grep -q '"check_ghost": *true' "$LEVEL"; then
    echo
    echo "== Ghosts =="
    python3 tools/check_ghost.py "$OUT/levelprobe.jsonl" "$OUT/snap/apple2gs" || status=1
fi
if grep -q '"check_text": *true' "$LEVEL"; then
    echo
    echo "== Text =="
    python3 tools/check_text.py "$LEVEL" "$OUT/levelprobe.jsonl" "$OUT/snap/apple2gs" || status=1
fi
if grep -q '"check_ambient": *true' "$LEVEL"; then
    echo
    echo "== Ambient =="
    python3 tools/check_ambient.py "$LEVEL" "$OUT/levelprobe.jsonl" || status=1
fi
# Editor preview: the simulator (tools/levelsim.py) must match the engine
# frame by frame (enemy slots) on every traced level
if grep -q '"probe_trace": *true' "$LEVEL"; then
    echo
    echo "== Simulator =="
    python3 tools/levelsim.py build/LT.LVL --check "$OUT/levelprobe.jsonl" || status=1
fi
exit $status
