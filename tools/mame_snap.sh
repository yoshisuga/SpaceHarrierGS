#!/bin/sh
# Headless MAME test run: boots GS/OS straight into SpaceHarrier and saves
# PNG snapshots at fixed emulated times, then exits.
#
# Usage: tools/mame_snap.sh [snap_times] [disk.2mg]
#   snap_times  comma-separated emulated seconds (default 70,72,74;
#               GS/OS boot takes ~60s of emulated time)
#   disk.2mg    game disk built by build.sh (default ./SpaceHarrier.2mg)
#
# How: copies your System 6 HDV to test/test.hdv (your original is never
# modified), replaces SYSTEM/Start with the game so it launches at boot, and
# copies the game assets to the volume root (the game opens files by partial
# path, which resolves to the boot volume when launched at startup).
# Snapshots land in test/snap/apple2gs/NNNN.png.
# MAME_LUA=path overrides the autoboot script (tools/leveltest.sh uses it).
# MAME_NO_RUN=1 only builds test/test.hdv (tools/play.sh uses it).
# MAME_EXTRA adds MAME options (e.g. "-wavwrite out.wav" to record the sound).
set -e
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
TIMES="${1:-70,72,74}"
DISK="${2:-$ROOT/SpaceHarrier.2mg}"
MAME_DIR="$HOME/Code/personal/mame"
BASE_HDV="$MAME_DIR/software/mbp.hdv"
OUT="$ROOT/test"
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
for f in "$SRC"/*#*; do
    case "$f" in */SpaceHarrier#*|*/Finder.*) continue ;; esac  # Start / Finder files
    "$CADIUS" ADDFILE "$OUT/test.hdv" $VOL "$f" >/dev/null
done
# Subfolders (PIC, PIC2, DRAGON, MUS): create each, then add its files one by
# one. (cadius ADDFOLDER copies a folder's *contents* into the target, not the
# folder itself, so it can't be used here.)
for d in "$SRC"/*/; do
    name=$(basename "$d")
    "$CADIUS" CREATEFOLDER "$OUT/test.hdv" "$VOL/$name" >/dev/null
    for f in "$d"*#*; do
        "$CADIUS" ADDFILE "$OUT/test.hdv" "$VOL/$name" "$f" >/dev/null
    done
done
# Fail loudly if an asset folder is missing (missing shapes compile to black boxes)
for d in "$SRC"/*/; do
    name=$(basename "$d")
    "$CADIUS" CATALOG "$OUT/test.hdv" | grep -q "^  /$name/" \
        || { echo "ERROR: $VOL/$name missing from test disk" >&2; exit 1; }
done

[ -n "$MAME_NO_RUN" ] && exit 0

# Use a copy of the user's IIgs battery RAM (Control Panel settings, incl.
# system speed). A fresh RTC defaults to slow speed and the game crawls.
rm -rf "$OUT/nvram"
mkdir -p "$OUT/nvram/apple2gs"
cp "$MAME_DIR/nvram/apple2gs/rtc" "$OUT/nvram/apple2gs/" 2>/dev/null || true

cd "$MAME_DIR"
# -nodebug: mame.ini has debug=1, which would open the debugger and stall.
# -window -nomaximize: mame.ini has window=0 (full screen) and maximize=1.
#   Full screen took over the display and forced a power-off once, so
#   every automated run must be windowed. Never drop these flags.
# -nomouse: otherwise MAME reads the host mouse and moves the Harrier
#   mid-test whenever the user moves theirs.
SNAP_TIMES="$TIMES" ./appulator apple2gs -sl7 cffa2 -hard1 "$OUT/test.hdv" \
    -window -nomaximize -resolution 640x480 -nomouse \
    -ramsize 8M -nodebug -nothrottle -video none -sound none -skip_gameinfo \
    -snapshot_directory "$OUT/snap" -nvram_directory "$OUT/nvram" \
    -cfg_directory "$OUT/cfg" \
    -autoboot_script "${MAME_LUA:-$ROOT/tools/mame_snap.lua}" $MAME_EXTRA \
    2>&1 | grep -E 'snapshot|PROBE|rror' || true
ls "$OUT/snap/apple2gs/"*.png
