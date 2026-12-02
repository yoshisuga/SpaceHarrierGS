#!/usr/bin/env python3
"""Level editor server (local only).

Usage: python3 tools/editor/server.py [--port 8765]
then open http://localhost:8765/

Serves the editor page and a small JSON API. The compiler (levelc.py) and
the simulator (levelsim.py) do all the work, so the preview shows what the
engine would do with exactly the bytes that go on the disk.

  GET  /api/levels               level files under levels/ (and levels/bosses/)
  GET  /api/level?name=x.json    a level's source text
  GET  /api/mtime?name=x.json    its modification time (the page polls it)
  POST /api/level?name=x.json    save (only if it parses and compiles)
  POST /api/simulate             body = level JSON text -> frames + sprites
  GET  /api/sprite/<key>.png     a sprite's frames side by side (game colours)

Enemy types imported as PNG frames (tools/sprites.py import) are drawn
with their art; other objects (FTA types, scenery, the dragon) as outlined
boxes of the engine's exact sizes. Nothing is written to the repository
except levels you save.
"""
import argparse
import io
import json
import os
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import levelc  # noqa: E402
import levelsim  # noqa: E402
import sprites  # noqa: E402

LEVELS = os.path.join(ROOT, "levels")

# The game's palette 0 ($0RGB): sprites use it; E is transparent.
GAME_PAL = [0x000, 0x000, 0x466, 0x449, 0xADA, 0x092, 0x640, 0x699,
            0xD94, 0xFD4, 0xD40, 0x69D, 0x0D4, 0x062, None, 0xFFF]

# Fixed (non-slot) natures: scenery and the dragon (sizes from App.Main.s)
FIXED = {0: "tree", 1: "rock", 2: "bush", 0x87: "dragon_head", 0x88: "dragon_mid",
         0x89: "dragon_back"}

ARGS = None
_atlas = {}      # key -> (png bytes, layout)


def rgb(c):
    return ((c >> 8) * 17, ((c >> 4) & 15) * 17, (c & 15) * 17, 255)


def frames_png(frames, data):
    """frames = [(offset, rows, bytes)], data = FTA shape bytes (2 px per
    byte, high nibble left, E transparent) -> (png, layout [x, w, h])."""
    from PIL import Image
    width = sum(2 * nb for _, _, nb in frames) + len(frames)
    height = max(r for _, r, _ in frames)
    img = Image.new("RGBA", (max(width, 1), max(height, 1)), (0, 0, 0, 0))
    px, layout, x0 = img.load(), [], 0
    for off, rows, nb in frames:
        for r in range(rows):
            for c in range(nb):
                i = off + r * nb + c
                if i >= len(data):
                    continue
                v = data[i]
                for k, n in enumerate((v >> 4, v & 15)):
                    if GAME_PAL[n] is not None:
                        px[x0 + 2 * c + k, r] = rgb(GAME_PAL[n])
        layout.append([x0, 2 * nb, rows])
        x0 += 2 * nb + 1
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue(), layout


def atlas(key):
    """(png or None, layout [[x, w, h]...]) for a sprite. Art is drawn only
    for types imported as PNG frames (sprites/<name>/NN.png); everything
    else is drawn as outlined boxes of the engine's sizes."""
    if key in _atlas:
        return _atlas[key]
    reg = sprites.registry()
    if key in reg:
        t = reg[key]
        if "source_frames" in t and all(os.path.exists(p) for p in sprites.frame_paths(t)):
            tp, data = sprites.pixels_from_frames(t)
            res = frames_png([(f["offset"], f["rows"], f["bytes"]) for f in tp["frames"]], data)
        else:
            res = (None, [[0, 2 * f["bytes"], f["rows"]] for f in t["frames"]])
    else:
        nat = next(n for n, k in FIXED.items() if k == key)
        res = (None, [[0, 2 * nb, r] for _, r, nb in levelsim.scenery_frames()[nat]])
    _atlas[key] = res
    return res


def sprite_info(src):
    """nature -> drawing info for this level: key, frame sizes, depths,
    animation, fly, has_art."""
    names = src.get("enemies") or levelc.DEFAULT_ENEMIES
    reg = sprites.registry()
    info = {}
    for i, n in enumerate(names):
        t = reg[n]
        png, layout = atlas(n)
        info[levelc.ESLOT_NATURES[i]] = {
            "key": n, "frames": layout, "depths": t["depths"], "anim": t["anim_frames"],
            "anim_speed": t["anim_speed"], "fly": "fly" in t["flags"], "art": png is not None}
    for nat, key in FIXED.items():
        png, layout = atlas(key)
        info[nat] = {"key": key, "frames": layout, "depths": len(layout), "anim": 0,
                     "anim_speed": 0, "fly": False, "art": png is not None}
    return info


PINGPONG = [0, 1, 2, 3, 3, 3, 2, 1]


def simulate(text):
    src = json.loads(text)
    data = levelc.compile_level(src)
    frames = levelsim.simulate(data, max_frames=src.get("editor_frames", 3000))
    info = sprite_info(src)
    out = []
    for f in frames:
        objs = []
        for o in f["objs"]:
            si = info.get(o["nature"])
            if not si:
                continue
            if si["anim"] and (o["depth"] == 0 or o.get("open")):
                fi = PINGPONG[(f["n"] >> si["anim_speed"]) & 7]
            else:
                fi = si["anim"] + min(o["depth"], si["depths"] - 1)
            _, w, h = si["frames"][fi]
            box = levelsim.project(o, ((h, w // 2), si["fly"]))
            # [slot, nature, x, alt, z, depth, open, frame, col, row] (col/row None = off)
            objs.append([o["slot"], o["nature"], o["x"], o["alt"], o["z"], o["depth"],
                         o.get("open", 0), fi] + (list(box[:2]) if box else [None, None]))
        out.append([f["step"], f["speed"], f["theme"], f["events"], objs])
    events = sorted(({"dist": e.get("dist", 0), "op": e.get("op")}
                     for e in src.get("events", [])), key=lambda e: e["dist"])
    return {"frames": out, "sprites": {str(k): v for k, v in info.items()},
            "events": events, "size": len(data)}


def level_path(name):
    p = os.path.normpath(os.path.join(LEVELS, name or ""))
    if not p.startswith(LEVELS + os.sep) or not p.endswith(".json"):
        raise ValueError("bad level name")
    return p


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *a):
        pass

    def send(self, code, body, ctype="application/json"):
        if not isinstance(body, bytes):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        try:
            if u.path in ("/", "/index.html"):
                return self.send(200, open(os.path.join(HERE, "index.html"), "rb").read(),
                                 "text/html; charset=utf-8")
            if u.path == "/api/levels":
                names = []
                for d, _, fs in os.walk(LEVELS):
                    for f in fs:
                        if f.endswith(".json"):
                            names.append(os.path.relpath(os.path.join(d, f), LEVELS))
                return self.send(200, sorted(names))
            if u.path == "/api/level":
                p = level_path(q.get("name", [""])[0])
                return self.send(200, open(p, "rb").read(), "text/plain; charset=utf-8")
            if u.path == "/api/mtime":
                p = level_path(q.get("name", [""])[0])
                return self.send(200, {"mtime": os.path.getmtime(p)})
            if u.path.startswith("/api/sprite/") and u.path.endswith(".png"):
                png, _ = atlas(u.path[len("/api/sprite/"):-4])
                if png is None:
                    return self.send(404, {"error": "no art"})
                return self.send(200, png, "image/png")
            self.send(404, {"error": "not found"})
        except Exception as e:
            self.send(400, {"error": str(e)})

    def do_POST(self):
        u = urlparse(self.path)
        q = parse_qs(u.query)
        text = self.rfile.read(int(self.headers.get("Content-Length", 0))).decode()
        try:
            if u.path == "/api/simulate":
                return self.send(200, simulate(text))
            if u.path == "/api/level":
                p = level_path(q.get("name", [""])[0])
                data = levelc.compile_level(json.loads(text))     # refuse broken levels
                with open(p, "w") as f:
                    f.write(text if text.endswith("\n") else text + "\n")
                return self.send(200, {"saved": os.path.relpath(p, ROOT), "size": len(data)})
            self.send(404, {"error": "not found"})
        except json.JSONDecodeError as e:
            self.send(400, {"error": f"JSON: {e}"})
        except (levelc.LevelError, KeyError, ValueError) as e:
            self.send(400, {"error": str(e)})
        except Exception as e:
            traceback.print_exc()
            self.send(500, {"error": f"{type(e).__name__}: {e}"})


def main():
    global ARGS
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ARGS = ap.parse_args()
    srv = ThreadingHTTPServer(("127.0.0.1", ARGS.port), Handler)
    print(f"level editor: http://localhost:{ARGS.port}/", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()
