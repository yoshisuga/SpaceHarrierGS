#!/usr/bin/env python3
"""Print segment offsets of labels from the Merlin32 listing.

Usage: python3 tools/syms.py MAINSEG_Output.txt ObjArray LevelStep ...
Output: ObjArray=3158,LevelStep=32E2,...   (hex offsets within the segment)
"""
import re
import sys

LINE = re.compile(r"\|\s*00/([0-9A-F]{4})\b[^|]*\|\s(\S+)")


def main():
    path, names = sys.argv[1], sys.argv[2:]
    found = {}
    with open(path, errors="replace") as f:
        for line in f:
            m = LINE.search(line)
            if m and m.group(2) in names and m.group(2) not in found:
                found[m.group(2)] = m.group(1)
    missing = [n for n in names if n not in found]
    if missing:
        sys.exit(f"labels not found in listing: {', '.join(missing)}")
    print(",".join(f"{n}={found[n]}" for n in names))


if __name__ == "__main__":
    main()
