#!/bin/sh
# Headless MAME test run: boots GS/OS straight into SpaceHarrier and saves
# PNG snapshots at fixed emulated times, then exits.
#
# Usage: tools/mame_snap.sh [snap_times] [disk.2mg]
#   snap_times  comma-separated emulated seconds (default 70,72,74;
#               GS/OS boot takes ~60s of emulated time)
#   disk.2mg    game disk built by build.sh (default ./SpaceHarrier.2mg)
#
# How: copies your System 6 HDV to .mametest/test.hdv (your original is never
# modified), replaces SYSTEM/Start with the game so it launches at boot, and
# copies the game assets to the volume root (the game opens files by partial
# path, which resolves to the boot volume when launched at startup).
# Snapshots land in .mametest/snap/apple2gs/NNNN.png.
set -e
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
TIMES="${1:-70,72,74}"
DISK="${2:-$ROOT/SpaceHarrier.2mg}"
MAME_DIR="$HOME/Code/personal/mame"
BASE_HDV="$MAME_DIR/software/mbp.hdv"
OUT="$ROOT/.mametest"
CADIUS="$ROOT/cadius"
VOL=/GSHARDDRIVE

rm -rf "$OUT/vol" "$OUT/snap"
mkdir -p "$OUT/vol"
# cadius silently extracts nothing when given an absolute output path
(cd "$OUT" && "$CADIUS" EXTRACTVOLUME "$DISK" vol/ >/dev/null)
SRC="$OUT/vol/s"

cp "$BASE_HDV" "$OUT/test.hdv"
cp "$SRC/SpaceHarrier#B30000" "$OUT/Start#B30000"
"$CADIUS" DELETEFILE "$OUT/test.hdv" $VOL/SYSTEM/Start >/dev/null
"$CADIUS" ADDFILE "$OUT/test.hdv" $VOL/SYSTEM "$OUT/Start#B30000" >/dev/null
for f in "$SRC"/*#000000; do
    "$CADIUS" ADDFILE "$OUT/test.hdv" $VOL "$f" >/dev/null
done
for d in "$SRC"/*/; do
    "$CADIUS" ADDFOLDER "$OUT/test.hdv" $VOL "${d%/}" >/dev/null
done

cd "$MAME_DIR"
# -nodebug: mame.ini has debug=1, which would open the debugger and stall.
SNAP_TIMES="$TIMES" ./appulator apple2gs -sl7 cffa2 -hard1 "$OUT/test.hdv" \
    -ramsize 8M -nodebug -nothrottle -video none -sound none -skip_gameinfo \
    -snapshot_directory "$OUT/snap" -nvram_directory "$OUT/nvram" \
    -cfg_directory "$OUT/cfg" -autoboot_script "$ROOT/tools/mame_snap.lua" \
    2>&1 | grep -E 'snapshot|rror' || true
ls "$OUT/snap/apple2gs/"*.png
