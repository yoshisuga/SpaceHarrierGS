#!/bin/sh
set -e
DISK="${1:-./SpaceHarrier.2mg}"
MERLIN="./Merlin32-1.1"
CADIUS="./cadius"
MACROS="./macros"
APP_NAME="SpaceHarrier"
APP_PATH="$(pwd)/$APP_NAME"
SRC="$HOME/Downloads/SpaceHarrierGSSource/Space.Harrier"

echo "==> Assembling..."
$MERLIN -V $MACROS App.s
# Two segments (game + music player): Merlin names the listings per segment.
# The tools read the game's as MAINSEG_Output.txt.
mv SpaceHarrier_S02_MAINSEG_Output.txt MAINSEG_Output.txt
rm -f SpaceHarrier_S03_ntpseg_Output.txt

echo "==> Updating app binary on disk: $DISK"
$CADIUS DELETEFILE "$DISK" /s/$APP_NAME 2>/dev/null || true
$CADIUS ADDFILE    "$DISK" /s "$APP_PATH"

echo "==> Syncing asset folders..."
# Create subdirs (silent if already exist)
$CADIUS CREATEFOLDER "$DISK" /s/MUS    2>/dev/null || true
$CADIUS CREATEFOLDER "$DISK" /s/PIC    2>/dev/null || true
$CADIUS CREATEFOLDER "$DISK" /s/PIC2   2>/dev/null || true
$CADIUS CREATEFOLDER "$DISK" /s/DRAGON 2>/dev/null || true

# Helper: delete-then-add a file (idempotent re-deploy)
add() {
    $CADIUS DELETEFILE "$DISK" "$2" 2>/dev/null || true
    $CADIUS ADDFILE    "$DISK" "$3" "$1"
}

# Root assets
add "$SRC/MOUNT"     /s/MOUNT     /s
add "$SRC/SHAPE.RUN" /s/SHAPE.RUN /s
add "$SRC/SIDEBAR"   /s/SIDEBAR   /s

# Text font (optional): FONT.BIN from the pixel font in fonts/ (tools/font.py)
FONT_OTF=$(ls fonts/*/*.otf fonts/*/*.ttf 2>/dev/null | head -1)
if [ -n "$FONT_OTF" ]; then
    # ...and TITLE.BIN, the large title font from the same glyphs
    # (TITLE_STYLE=blue for the other colour style)
    python3 tools/font.py "$FONT_OTF" --out build/FONT.BIN \
        --title build/TITLE.BIN --style "${TITLE_STYLE:-gold}"
    cp build/FONT.BIN "build/FONT.BIN#060000"
    add "$(pwd)/build/FONT.BIN#060000" /s/FONT.BIN /s
    cp build/TITLE.BIN "build/TITLE.BIN#060000"
    add "$(pwd)/build/TITLE.BIN#060000" /s/TITLE.BIN /s
fi

# Game music (optional): music/MUSIC.NTP, a NinjaTracker+ song (docs/music.md).
# Not in the repo; with no file the game is silent.
# NO_EXTRAS=1 ./build.sh leaves music/ and sfx/ out (a clean disk to share).
if [ -z "$NO_EXTRAS" ] && [ -f music/MUSIC.NTP ]; then
    mkdir -p build
    cp music/MUSIC.NTP "build/MUSIC.NTP#060000"
    add "$(pwd)/build/MUSIC.NTP#060000" /s/MUSIC.NTP /s
else
    $CADIUS DELETEFILE "$DISK" /s/MUSIC.NTP 2>/dev/null || true
fi

# Level songs (optional): music/<name>.ntp besides MUSIC.NTP go to
# /s/SONGS/<NAME>.NTP for the levels' "music" events (docs/music.md).
if [ -z "$NO_EXTRAS" ]; then
    for f in music/*.ntp music/*.NTP; do
        [ -e "$f" ] || continue
        n=$(basename "$f" | tr '[:lower:]' '[:upper:]')
        [ "$n" = "MUSIC.NTP" ] && continue
        $CADIUS CREATEFOLDER "$DISK" /s/SONGS 2>/dev/null || true
        cp "$f" "build/$n#060000"
        add "$(pwd)/build/$n#060000" "/s/SONGS/$n" /s/SONGS
    done
fi

# Sound effects (optional): sfx/<name>.wav packed into SFX.BIN by
# tools/sfx.py (docs/sound.md). Not in the repo; no WAVs, no effects.
if [ -z "$NO_EXTRAS" ] && ls sfx/*.wav >/dev/null 2>&1; then
    mkdir -p build
    python3 tools/sfx.py build sfx -o "build/SFX.BIN#060000"
    add "$(pwd)/build/SFX.BIN#060000" /s/SFX.BIN /s
else
    $CADIUS DELETEFILE "$DISK" /s/SFX.BIN 2>/dev/null || true
fi

# FTA's music files (loaded but not played)
add "$SRC/MUS/BLUE.WBNK"   /s/MUS/BLUE.WBNK   /s/MUS
add "$SRC/MUS/BLUE.MONDAY"  /s/MUS/BLUE.MONDAY  /s/MUS

# Shapes — PIC
add "$SRC/PIC/EXPLO.SHP"    /s/PIC/EXPLO.SHP    /s/PIC
add "$SRC/PIC/TIR.SHP"      /s/PIC/TIR.SHP      /s/PIC
add "$SRC/PIC/NUM.SHP"      /s/PIC/NUM.SHP      /s/PIC
add "$SRC/PIC/OMBRE.SHP"    /s/PIC/OMBRE.SHP    /s/PIC

# Enemy bullets: the player shot (TIR.SHP) spun and scaled at build time
# by tools/make_ebullet.py; the output stays in build/ (not in the repo)
mkdir -p build
python3 tools/make_ebullet.py --src "$SRC/PIC/TIR.SHP" --out "build/EBULLET.SHP"
add "$(pwd)/build/EBULLET.SHP" /s/PIC/EBULLET.SHP /s/PIC

# Shapes — PIC2
add "$SRC/PIC2/DIVERS.SHP"  /s/PIC2/DIVERS.SHP  /s/PIC2

# Shapes — DRAGON
add "$SRC/DRAGON/FACE.SHP"  /s/DRAGON/FACE.SHP  /s/DRAGON
add "$SRC/DRAGON/MID.SHP"   /s/DRAGON/MID.SHP   /s/DRAGON
add "$SRC/DRAGON/BACK.SHP"  /s/DRAGON/BACK.SHP  /s/DRAGON

# Sprites: sprites/*.json (enemies and scenery, including tree/rock/bush)
# packed into .SPR files (docs/sprites.md), loaded per level into the 4
# enemy and 4 scenery slots. Old per-type files are removed.
echo "==> Packing sprites..."
rm -rf build/SPR && python3 tools/sprites.py build --src "$SRC" --out build/SPR
$CADIUS CREATEFOLDER "$DISK" /s/SPR 2>/dev/null || true
for f in build/SPR/*.SPR; do
    n=$(basename "$f")
    cp "$f" "build/SPR/$n#060000"
    $CADIUS DELETEFILE "$DISK" "/s/SPR/$n" 2>/dev/null || true
    $CADIUS ADDFILE    "$DISK" /s/SPR "$(pwd)/build/SPR/$n#060000"
done
for old in PIC2/SHIP.SHP PIC2/TRIDENT.SHP PIC/ROBOT.SHP PIC/TIRANIM.SHP DRAGON/DER.SHP \
           PIC/TREE.SHAPE PIC/PIERRE.SHP PIC/BUISSON.SHP; do
    $CADIUS DELETEFILE "$DISK" "/s/$old" 2>/dev/null || true
done

# Backdrops: backdrops/*.png (docs/backdrops.md) packed to /s/BACK/<NAME>.BD;
# a level loads the ones it uses at level start
echo "==> Packing backdrops..."
rm -rf build/BACK && mkdir -p build/BACK
$CADIUS CREATEFOLDER "$DISK" /s/BACK 2>/dev/null || true
for f in backdrops/*.png; do
    [ -e "$f" ] || continue
    n=$(basename "$f" .png | tr '[:lower:]' '[:upper:]' | cut -c1-8).BD
    python3 tools/backdrop.py pack "$f" "build/BACK/$n#060000" >/dev/null
    $CADIUS DELETEFILE "$DISK" "/s/BACK/$n" 2>/dev/null || true
    $CADIUS ADDFILE    "$DISK" /s/BACK "$(pwd)/build/BACK/$n#060000"
done

# Levels — compile JSON sources (docs/level-format.md) and add to /s/LEVELS.
# The #060000 suffix tells cadius the ProDOS type (BIN $06).
echo "==> Compiling levels..."
mkdir -p build
python3 tools/levelc.py levels/level1.json -o "build/L1.LVL#060000"
$CADIUS CREATEFOLDER "$DISK" /s/LEVELS 2>/dev/null || true
$CADIUS DELETEFILE "$DISK" /s/LEVELS/L1.LVL 2>/dev/null || true
$CADIUS ADDFILE    "$DISK" /s/LEVELS "$(pwd)/build/L1.LVL#060000"

echo "==> Copying disk image to iCloud Drive..."
cp "$DISK" "$HOME/Library/Mobile Documents/com~apple~CloudDocs/SpaceHarrier.2mg"

echo "==> Done. $APP_NAME + assets on the disk."
