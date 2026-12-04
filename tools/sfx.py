#!/usr/bin/env python3
"""Sound effects: pack WAVs into SFX.BIN for the game (docs/sound.md).

Usage:
    python3 tools/sfx.py build sfx/ -o build/SFX.BIN
    python3 tools/sfx.py list build/SFX.BIN
    python3 tools/sfx.py wav build/SFX.BIN ready out.wav
    python3 tools/sfx.py testtone out.wav        (a generated test sound)

build: every sfx/<name>.wav whose name is in NAMES (any rate, 8/16-bit,
mono or stereo) becomes 8-bit mono at RATE Hz, trimmed of silence at both
ends and normalised. Sample value 0 stops an Ensoniq oscillator, so samples
run 1-255 (128 = silence). Unknown WAV names are reported and skipped.

SFX.BIN layout (all little-endian):
    "SFX1"                          magic
    word   count                    = len(NAMES); a sound's ID is its index
    count x { long offset, long length, word freq }
                                    offset from file start; length 0 = none;
                                    freq = the DOC frequency for RATE
    sample data

The game streams a sound through NinjaTracker+'s NTPstreamsound, which
copies 256 bytes at a time from the sample into a 512-byte buffer in sound
RAM and stops when its pointer passes the end. Each sound is followed by
PAD bytes of silence: the length includes 512 of them (so the stop doesn't
cut the last of the sound) and 256 more are there for the last copy.
The game loads the file at the start of bank $58 (SFX_BASE), and the
player copies with a 16-bit index inside one bank, so no sound may cross a
64 KB boundary of the file: a sound that would is moved to the next bank
(the gap is unused). The file may use up to BANKS banks.
"""
import argparse
import math
import os
import struct
import sys
import wave

# Sound IDs (App.Main.s SFX_* equates use the same order)
NAMES = ["ready", "shot", "explode", "hit", "scream", "deflect", "sight", "getready"]

SCAN = 894886 / 34          # DOC scan rate with all 32 oscillators on (Hz)
FREQ = 256                  # DOC frequency register: SCAN * FREQ / 512 Hz
RATE = SCAN * FREQ / 512    # = SCAN / 2, about 13160 Hz
PAD = 768                   # silence after each sound
PAD_IN_LEN = 512
MAGIC = b"SFX1"
BANKS = 3                   # App.Main.s SFX_BANKS
BANK = 0x10000
MAX_FILE = BANKS * BANK


def read_wav(path):
    """Mono float samples (-1..1) and the rate of a PCM WAV."""
    w = wave.open(path)
    ch, width, rate, n = w.getnchannels(), w.getsampwidth(), w.getframerate(), w.getnframes()
    raw = w.readframes(n)
    if width == 1:
        vals = [(b - 128) / 128 for b in raw]
    elif width == 2:
        vals = [v / 32768 for v in struct.unpack(f"<{len(raw) // 2}h", raw)]
    else:
        raise SystemExit(f"{path}: {8 * width}-bit WAVs are not supported (use 8 or 16)")
    mono = [sum(vals[i:i + ch]) / ch for i in range(0, len(vals), ch)]
    return mono, rate


def resample(s, src, dst):
    if not s:
        return []
    n = max(1, int(len(s) * dst / src))
    out = []
    for i in range(n):
        x = i * src / dst
        j = int(x)
        f = x - j
        a = s[min(j, len(s) - 1)]
        b = s[min(j + 1, len(s) - 1)]
        out.append(a + (b - a) * f)
    return out


def to_8bit(s):
    """Trim silence, normalise, map to 1..255 (128 = 0)."""
    th = 0.02
    lo = next((i for i, v in enumerate(s) if abs(v) > th), len(s))
    hi = next((i for i in range(len(s) - 1, -1, -1) if abs(s[i]) > th), -1)
    s = s[lo:hi + 1]
    peak = max((abs(v) for v in s), default=0)
    g = 0.95 / peak if peak else 1
    return bytes(max(1, min(255, 128 + round(v * g * 127))) for v in s)


def build(src_dir, out):
    sounds = {}
    for f in sorted(os.listdir(src_dir)):
        if not f.lower().endswith(".wav"):
            continue
        name = f[:-4].lower()
        if name not in NAMES:
            print(f"skipped {f}: not one of {', '.join(NAMES)}", file=sys.stderr)
            continue
        s, rate = read_wav(os.path.join(src_dir, f))
        sounds[name] = to_8bit(resample(s, rate, RATE))
    head = 4 + 2 + 10 * len(NAMES)
    table, data = [], bytearray()
    for name in NAMES:
        d = sounds.get(name)
        if not d:
            table.append((0, 0))
            continue
        size = len(d) + PAD             # bytes the player may read
        if size > BANK - head:
            raise SystemExit(f"{name}.wav is {len(d) / RATE:.1f} s; one sound can be at most "
                             f"{(BANK - head - PAD) / RATE:.1f} s")
        off = head + len(data)
        if off // BANK != (off + size - 1) // BANK:     # would cross a bank: next bank
            gap = BANK - off % BANK
            data += bytes([128]) * gap
            off += gap
        table.append((off, len(d) + PAD_IN_LEN))
        data += d + bytes([128]) * PAD
    blob = MAGIC + struct.pack("<H", len(NAMES))
    for off, ln in table:
        blob += struct.pack("<IIH", off, ln, FREQ if ln else 0)
    blob += data
    if len(blob) > MAX_FILE:
        raise SystemExit(f"SFX.BIN would be {len(blob)} bytes; the limit is {MAX_FILE} "
                         f"({BANKS} banks, about {MAX_FILE / RATE:.0f} s of sound in all)")
    with open(out, "wb") as fh:
        fh.write(blob)
    for name in NAMES:
        if name in sounds:
            print(f"  {name:8} {len(sounds[name]) / RATE:5.2f} s  {len(sounds[name]):6} bytes")
    print(f"{out}: {len(blob)} bytes, {len(sounds)} sound(s) at {RATE:.0f} Hz")


def entries(path):
    b = open(path, "rb").read()
    if b[:4] != MAGIC:
        raise SystemExit(f"{path}: not an SFX.BIN file")
    n, = struct.unpack_from("<H", b, 4)
    out = []
    for i in range(n):
        off, ln, fr = struct.unpack_from("<IIH", b, 6 + 10 * i)
        name = NAMES[i] if i < len(NAMES) else f"#{i}"
        out.append((i, name, off, ln, fr, b[off:off + ln - PAD_IN_LEN] if ln else b""))
    return out


def write_wav(path, data, rate):
    w = wave.open(path, "wb")
    w.setnchannels(1)
    w.setsampwidth(1)
    w.setframerate(round(rate))
    w.writeframes(data)
    w.close()


def testtone(path):
    """1 s: a falling sweep, then 1000 Hz for 0.4 s (to check the pitch)."""
    r = 22050
    s = []
    ph = 0.0
    for i in range(int(0.6 * r)):
        f = 1500 - 1200 * i / (0.6 * r)
        ph += 2 * math.pi * f / r
        s.append(0.8 * math.sin(ph))
    for i in range(int(0.4 * r)):
        s.append(0.8 * math.sin(2 * math.pi * 1000 * i / r))
    w = wave.open(path, "wb")
    w.setnchannels(1)
    w.setsampwidth(2)
    w.setframerate(r)
    w.writeframes(struct.pack(f"<{len(s)}h", *(int(v * 32767) for v in s)))
    w.close()
    print(f"{path}: 1.0 s test sound")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    b = sub.add_parser("build", help="sfx/*.wav -> SFX.BIN")
    b.add_argument("dir")
    b.add_argument("-o", "--out", required=True)
    l = sub.add_parser("list", help="show what an SFX.BIN holds")
    l.add_argument("file")
    w = sub.add_parser("wav", help="write one packed sound back out as a WAV")
    w.add_argument("file")
    w.add_argument("name")
    w.add_argument("out")
    t = sub.add_parser("testtone", help="write a generated test sound")
    t.add_argument("out")
    a = ap.parse_args()
    if a.cmd == "build":
        build(a.dir, a.out)
    elif a.cmd == "list":
        for i, name, off, ln, fr, d in entries(a.file):
            print(f"{i}  {name:8} " + (f"{len(d) / RATE:5.2f} s  {len(d):6} bytes  offset ${off:04X}"
                                        if ln else "-"))
    elif a.cmd == "wav":
        for i, name, off, ln, fr, d in entries(a.file):
            if name == a.name:
                if not ln:
                    raise SystemExit(f"no '{a.name}' sound in {a.file}")
                write_wav(a.out, d, RATE)
                print(f"{a.out}: {len(d) / RATE:.2f} s")
                return
        raise SystemExit(f"unknown sound '{a.name}' (names: {', '.join(NAMES)})")
    else:
        testtone(a.out)


if __name__ == "__main__":
    sys.exit(main())
