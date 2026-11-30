#!/bin/sh
# Level placement test: run a level in MAME (windowed, headless) and check
# every object on screen is where the engine's projection says it should be.
#
# Usage: tools/leveltest.sh levels/test_place.json "4,8,12,16"
#
# 1. Compiles the level and puts it on a COPY of SpaceHarrier.2mg as
#    /s/LEVELS/L1.LVL (SpaceHarrier.2mg itself is not changed).
#    Uses the SpaceHarrier binary already on that disk: run ./build.sh
#    first if the code changed.
# 2. Boots it via tools/mame_snap.sh with tools/mame_levelprobe.lua, which
#    snapshots each listed LevelStep and logs the object table shown.
# 3. Runs tools/check_level_shots.py: expected vs actual sprite boxes,
#    annotated images and a report in .mametest/levelcheck/.
set -e
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
LEVEL="${1:?usage: tools/leveltest.sh level.json steps}"
STEPS="${2:?usage: tools/leveltest.sh level.json steps}"
OUT="$ROOT/.mametest"
DISK="$OUT/leveltest.2mg"

mkdir -p "$OUT" build
python3 tools/levelc.py "$LEVEL" -o "build/LT.LVL"
cp SpaceHarrier.2mg "$DISK"
mkdir -p build/lt && cp build/LT.LVL "build/lt/L1.LVL#060000"
./cadius CREATEFOLDER "$DISK" /s/LEVELS >/dev/null 2>&1 || true
./cadius DELETEFILE "$DISK" /s/LEVELS/L1.LVL >/dev/null 2>&1 || true
./cadius ADDFILE "$DISK" /s/LEVELS "$ROOT/build/lt/L1.LVL#060000" >/dev/null

PROBE_SYMS=$(python3 tools/syms.py MAINSEG_Output.txt Decalage_Y Shape_Hauteur \
    ObjArray ObjZ LevelStep Ligne_Damier Coordonnee_X HarrierRow HarrierCol)
export PROBE_SYMS PROBE_STEPS="$STEPS" PROBE_LOG="$OUT/levelprobe.jsonl"
export MAME_LUA="$ROOT/tools/mame_levelprobe.lua"
tools/mame_snap.sh 0 "$DISK"

python3 tools/check_level_shots.py "$OUT/levelprobe.jsonl" "$OUT/snap/apple2gs" \
    "$OUT/levelcheck"
