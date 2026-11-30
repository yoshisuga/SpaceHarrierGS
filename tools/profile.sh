#!/bin/sh
# Profile the game in MAME (windowed, headless): counts memory accesses per
# routine for a few emulated seconds of the regular level, then summarises.
# Usage: tools/profile.sh [seconds]   (default 4)
set -e
cd "$(dirname "$0")/.."
OUT="$(pwd)/.mametest"
mkdir -p "$OUT"
PROFILE_SYMS=$(python3 tools/syms.py MAINSEG_Output.txt Decalage_Y LevelStep)
export PROFILE_SYMS PROFILE_SECS="${1:-4}" PROFILE_OUT="$OUT/profile.txt"
export MAME_LUA="$(pwd)/tools/mame_profile.lua"
tools/mame_snap.sh 0 >/dev/null 2>&1 || true
python3 tools/profile.py "$OUT/profile.txt" MAINSEG_Output.txt
