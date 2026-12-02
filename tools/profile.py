#!/usr/bin/env python3
"""Summarise a tools/mame_profile.lua histogram by routine.

Usage: python3 tools/profile.py profile.txt [MAINSEG_Output.txt]

Game-segment addresses are mapped to the nearest preceding global label in
the Merlin32 listing; compiled routines are grouped by bank.
"""
import re
import sys

BANKS = {0x44: "TABLE_ROUT jumps (bank $44)", 0x45: "Damier_Rout (checkerboard)",
         0x46: "Clear_Rout", 0x47: "Man_Rout (Harrier sprite)",
         0x48: "Mountain_Rout", 0x49: "ROUT0 sprites (tree/explo/tir/rock/shadow)",
         0x4A: "ROUT1 sprites (bush/ship/tiranim)", 0x4B: "ROUT2 sprites (trident/robot)",
         0x4F: "ROUT3 sprites (dragon)", 0x50: "ROUT4 sprites (dragon)"}
LABEL = re.compile(r"\|\s*00/([0-9A-F]{4})\b[^|]*\|\s([A-Za-z_][A-Za-z0-9_]*)\b")


def main():
    prof = sys.argv[1]
    listing = sys.argv[2] if len(sys.argv) > 2 else "MAINSEG_Output.txt"
    labels = []
    for line in open(listing, errors="replace"):
        m = LABEL.search(line)
        # labels on their own line ("Empty") count too, e.g. WaitVBL
        # (some label-only lines carry no type column at all)
        if m and "Equivalence" not in line and "| Data" not in line:
            labels.append((int(m.group(1), 16), m.group(2)))
    labels.sort()
    lines = open(prof).read().split("\n")
    base = int(lines[0].split()[1], 16)
    secs = float(lines[1].split()[1])
    total = int(lines[2].split()[1])
    steps = frames = None
    if lines[3].startswith("steps"):
        steps = int(lines[3].split()[1])
        lines = lines[:3] + lines[4:]
    if lines[3].startswith("frames"):
        frames = int(lines[3].split()[1])
        lines = lines[:3] + lines[4:]
    if frames:
        print(f"{frames} game frames in {secs:.2f} emulated s: {frames / secs:.2f} frames/s")
    if steps is not None:
        print(f"{steps} level steps in {secs:.2f} emulated s ({steps / secs:.2f} per second; "
              "the level advances with time, not frames)")
    buckets = {}
    for l in lines[3:]:
        if not l.strip():
            continue
        pc, n = l.split()
        pc, n = int(pc, 16), int(n)
        bank = pc >> 16
        if bank == base >> 16 and 0 <= pc - base < 0x10000:
            off = pc - base
            name = "?"
            for a, lab in labels:
                if a <= off:
                    name = lab
                else:
                    break
        elif bank in BANKS:
            name = BANKS[bank]
        else:
            name = f"bank ${bank:02X} (toolbox/ROM/other)"
        buckets[name] = buckets.get(name, 0) + n
    print(f"{total} memory accesses in {secs:.2f} emulated s "
          f"({total / secs / 1e6:.2f} M/s)\n")
    print(f"{'share':>6}  {'accesses':>10}  routine")
    for name, n in sorted(buckets.items(), key=lambda kv: -kv[1])[:25]:
        print(f"{n / total:6.1%}  {n:10d}  {name}")


if __name__ == "__main__":
    main()
