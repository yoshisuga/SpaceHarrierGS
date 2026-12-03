#!/bin/sh
# Profile the game in MAME (windowed, headless): counts memory accesses per
# routine for a few emulated seconds of the regular level, then summarises.
# Usage: tools/profile.sh [seconds] [disk.2mg] [from-step]
#        (default 4 s, SpaceHarrier.2mg, from LevelStep 20;
#        tools/play.sh level.json makes test/play.2mg with any level)
set -e
cd "$(dirname "$0")/.."
OUT="$(pwd)/test"
mkdir -p "$OUT"
PROFILE_SYMS=$(python3 tools/syms.py MAINSEG_Output.txt Decalage_Y SegSelf LevelStep _fpsFrames FrameTicks)
export PROFILE_SYMS PROFILE_SECS="${1:-4}" PROFILE_OUT="$OUT/profile.txt"
export PROFILE_FROM="${3:-20}"
DISK=""
[ -n "$2" ] && DISK="$(cd "$(dirname "$2")" && pwd)/$(basename "$2")"   # absolute: mame_snap cds
export MAME_LUA="$(pwd)/tools/mame_profile.lua"
rm -f "$OUT/profile.txt"
tools/mame_snap.sh 0 $DISK >/dev/null 2>&1 || true
[ -f "$OUT/profile.txt" ] || { echo "profile run failed (no $OUT/profile.txt)" >&2; exit 1; }
python3 tools/profile.py "$OUT/profile.txt" MAINSEG_Output.txt
