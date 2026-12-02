#!/usr/bin/env python3
"""Draw the example backdrops (original, procedural): backdrops/city.png and
backdrops/forest.png, 512 x 14, transparent sky. Seeded, so they redraw
the same. Usage: python3 tools/demos/backdrops.py"""
import math
import os
import random
import sys

from PIL import Image

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from backdrop import RGB, ROWS, WIDTH   # noqa: E402

OUT = os.path.join(os.path.dirname(__file__), "..", "..", "backdrops")


def save(grid, name):
    img = Image.new("RGBA", (WIDTH, ROWS), (0, 0, 0, 0))
    for y in range(ROWS):
        for x in range(WIDTH):
            if grid[y][x]:
                img.putpixel((x, y), RGB[grid[y][x]] + (255,))
    os.makedirs(OUT, exist_ok=True)
    img.save(os.path.join(OUT, name + ".png"))
    print("wrote", os.path.join("backdrops", name + ".png"))


def city():
    rnd = random.Random(7)
    g = [[0] * WIDTH for _ in range(ROWS)]
    x = 0
    while x < WIDTH:
        w = min(rnd.randint(8, 22), WIDTH - x)
        h = rnd.randint(5, 13)
        body = rnd.choice([2, 7, 3])
        for xx in range(x, x + w):
            for y in range(ROWS - h, ROWS):
                g[y][xx] = body
        # lit windows: every other pixel on every other row
        for y in range(ROWS - h + 2, ROWS - 1, 2):
            for xx in range(x + 2, x + w - 2, 2):
                if rnd.random() < 0.45:
                    g[y][xx] = 9
        if h >= 11 and w >= 10 and rnd.random() < 0.6:   # antenna
            ax = x + w // 2
            for y in range(ROWS - h - 2, ROWS - h):
                if y >= 0:
                    g[y][ax] = 2
        x += w + rnd.choice([0, 0, 1, 2])
    return g


def forest():
    rnd = random.Random(11)
    g = [[0] * WIDTH for _ in range(ROWS)]
    # rolling hills (periodic, so the band wraps cleanly)
    for x in range(WIDTH):
        t = 2 * math.pi * x / WIDTH
        top = int(round(8.5 + 2 * math.sin(3 * t) + 1.3 * math.sin(7 * t + 1)))
        for y in range(top, ROWS):
            g[y][x] = 13
    # pines on the hills
    x = 0
    while x < WIDTH:
        h = rnd.randint(5, 11)
        colour = rnd.choice([5, 12, 13])
        for y in range(h):
            half = (y + 1) // 2
            for xx in range(x - half, x + half + 1):
                g[ROWS - h + y][xx % WIDTH] = colour
        g[ROWS - h][x % WIDTH] = colour
        x += rnd.randint(4, 9)
    return g


if __name__ == "__main__":
    save(city(), "city")
    save(forest(), "forest")
