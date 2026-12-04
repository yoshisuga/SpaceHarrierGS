#!/bin/sh
# Put a level on test/test.hdv to play it in MAME, without testing it.
#
# Usage: tools/play.sh levels/demo_showcase.json
#
# Like tools/leveltest.sh up to the disk: rebuilds the game if sprites
# changed (run ./build.sh yourself after engine changes), compiles the
# level onto a copy of SpaceHarrier.2mg as LEVELS/L1.LVL, and makes
# test/test.hdv (System 6 that boots straight into the game), with
# music/MUSIC.NTP and sfx/*.wav if there are any. No MAME
# run, no checks. Then boot it with the command it prints.
set -e
cd "$(dirname "$0")/.."
ROOT="$(pwd)"
LEVEL="${1:?usage: tools/play.sh level.json}"
DISK="$ROOT/test/play.2mg"

mkdir -p test build/lt
if [ -n "$(find sprites backdrops -newer SpaceHarrier.2mg -type f 2>/dev/null | head -1)" ]; then
    echo "sprites or backdrops changed since SpaceHarrier.2mg was built: running ./build.sh"
    ./build.sh >/dev/null
fi
python3 tools/levelc.py "$LEVEL" -o build/LT.LVL
cp SpaceHarrier.2mg "$DISK"
cp build/LT.LVL "build/lt/L1.LVL#060000"
./cadius CREATEFOLDER "$DISK" /s/LEVELS >/dev/null 2>&1 || true
./cadius DELETEFILE "$DISK" /s/LEVELS/L1.LVL >/dev/null 2>&1 || true
./cadius ADDFILE "$DISK" /s/LEVELS "$ROOT/build/lt/L1.LVL#060000" >/dev/null
if [ -z "$NO_EXTRAS" ] && [ -f music/MUSIC.NTP ]; then          # the game's song (docs/music.md)
    cp music/MUSIC.NTP "build/lt/MUSIC.NTP#060000"
    ./cadius DELETEFILE "$DISK" /s/MUSIC.NTP >/dev/null 2>&1 || true
    ./cadius ADDFILE "$DISK" /s "$ROOT/build/lt/MUSIC.NTP#060000" >/dev/null
    echo "with music/MUSIC.NTP"
fi
if [ -z "$NO_EXTRAS" ]; then              # level songs (docs/music.md)
    for f in music/*.ntp music/*.NTP; do
        [ -e "$f" ] || continue
        n=$(basename "$f" | tr '[:lower:]' '[:upper:]')
        [ "$n" = "MUSIC.NTP" ] && continue
        ./cadius CREATEFOLDER "$DISK" /s/SONGS >/dev/null 2>&1 || true
        cp "$f" "build/lt/$n#060000"
        ./cadius DELETEFILE "$DISK" "/s/SONGS/$n" >/dev/null 2>&1 || true
        ./cadius ADDFILE "$DISK" /s/SONGS "$ROOT/build/lt/$n#060000" >/dev/null
        echo "with song $n"
    done
fi
if [ -z "$NO_EXTRAS" ] && ls sfx/*.wav >/dev/null 2>&1; then    # sound effects (docs/sound.md)
    python3 tools/sfx.py build sfx -o "build/lt/SFX.BIN#060000" >/dev/null
    ./cadius DELETEFILE "$DISK" /s/SFX.BIN >/dev/null 2>&1 || true
    ./cadius ADDFILE "$DISK" /s "$ROOT/build/lt/SFX.BIN#060000" >/dev/null
    echo "with sfx/*.wav"
fi
MAME_NO_RUN=1 tools/mame_snap.sh 0 "$DISK"
echo "test/test.hdv now boots $LEVEL. In ~/Code/personal/mame:"
echo "./appulator apple2gs -window -nomaximize -nodebug -ramsize 8M -sl7 cffa2 -hard1 $ROOT/test/test.hdv"
