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
  GET  /sprites                  the sprite tool (import images, preview, save)
  GET  /api/sprites              sprite types (sprites/*.json)
  GET  /api/sprites/frames?name= a type's frames (PNG data URLs if imported)
  POST /api/sprites/plan         body = import options + images: preview only
  POST /api/sprites/save         same, and write sprites/<name>... (tools/sprites.py)

Enemy types imported as PNG frames (tools/sprites.py import) are drawn
with their art; other objects (FTA types, scenery, the dragon) as outlined
boxes of the engine's exact sizes. Nothing is written to the repository
except levels you save.
"""
import argparse
import base64
import io
import shutil
import tempfile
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

# Fixed (non-slot) natures: the dragon (sizes from App.Main.s)
FIXED = {0x87: "dragon_head", 0x88: "dragon_mid", 0x89: "dragon_back"}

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
    """(png or None, layout [[x, w, h]...]) for a sprite. Drawn with art:
    types imported as PNG frames (sprites/<name>/NN.png), and scenery types
    from their packed build file (build/SPR, made by ./build.sh). Enemy
    types made from the FTA/arcade files and the dragon stay outlined boxes
    of the engine's sizes (import your own art to see them drawn)."""
    reg = sprites.registry()
    # cached until the type's files change (re-import, rebuild)
    stamp = None
    if key in reg:
        t = reg[key]
        files = [os.path.join(sprites.ROOT, "sprites", key + ".json"), spr_path(t)]
        if "source_frames" in t:
            files += sprites.frame_paths(t)
        stamp = tuple(os.path.getmtime(f) if os.path.exists(f) else 0 for f in files)
    if key in _atlas and _atlas[key][0] == stamp:
        return _atlas[key][1]
    if key in reg:
        t = reg[key]
        if "source_frames" in t and all(os.path.exists(p) for p in sprites.frame_paths(t)):
            tp, data = sprites.pixels_from_frames(t)
            res = frames_png([(f["offset"], f["rows"], f["bytes"]) for f in tp["frames"]], data)
        elif t.get("kind") == "scenery" and os.path.exists(spr_path(t)):
            u = sprites.unpack(open(spr_path(t), "rb").read())
            res = frames_png([(f["offset"], f["rows"], f["bytes"]) for f in u["frames"]], u["data"])
        else:
            res = (None, [[0, 2 * f["bytes"], f["rows"]] for f in t["frames"]])
    else:
        nat = next(n for n, k in FIXED.items() if k == key)
        res = (None, [[0, 2 * nb, r] for _, r, nb in levelsim.dragon_frames()[nat]])
    _atlas[key] = (stamp, res)
    return res


def spr_path(t):
    return os.path.join(ROOT, "build", "SPR", t["file"])


def sprite_info(src):
    """nature -> drawing info for this level: key, frame sizes, depths,
    animation, fly, has_art."""
    reg = sprites.registry()
    info = {}
    for key, natures, default in (("enemies", levelc.ESLOT_NATURES, levelc.DEFAULT_ENEMIES),
                                  ("scenery", levelc.SSLOT_NATURES, levelc.DEFAULT_SCENERY)):
        for i, n in enumerate(src.get(key) or default):
            t = reg[n]
            png, layout = atlas(n)
            info[natures[i]] = {
                "key": n, "kind": t.get("kind", "enemy"), "frames": layout,
                "depths": t["depths"], "anim": t["anim_frames"], "anim_speed": t["anim_speed"],
                "anim_depths": t.get("anim_depths", 0), "type": t,
                "fly": "fly" in t["flags"], "art": png is not None}
    for nat, key in FIXED.items():
        png, layout = atlas(key)
        info[nat] = {"key": key, "kind": "boss", "frames": layout, "depths": len(layout), "anim": 0,
                     "anim_speed": 0, "fly": False, "art": png is not None}
    return info


PINGPONG = [0, 1, 2, 3, 3, 3, 2, 1]


def backdrop_png(name):
    """A backdrop's band as a PNG (sky transparent): backdrops/<name>.png,
    or FTA's MOUNT for "mountains". None if there's no such file."""
    import backdrop
    from PIL import Image
    if name == "mountains":
        p = os.path.join(os.path.expanduser("~/Downloads/SpaceHarrierGSSource/Space.Harrier"),
                         "MOUNT")
        if not os.path.exists(p):
            return None
        rows = backdrop.unpack(open(p, "rb").read())
    else:
        if not name.replace("_", "").isalnum():
            return None
        p = os.path.join(ROOT, "backdrops", name + ".png")
        if not os.path.exists(p):
            return None
        rows = backdrop.indices(Image.open(p))
    img = Image.new("RGBA", (backdrop.WIDTH, backdrop.ROWS))
    img.putdata([(0, 0, 0, 0) if i in (0, 4, 14) else backdrop.RGB[i] + (255,)
                 for row in rows for i in row])
    buf = io.BytesIO()
    img.save(buf, "PNG")
    return buf.getvalue()


def font_rows():
    """FONT.BIN glyphs (docs/text.md) as 64 x 8 row bitmasks (bit 7 = left
    pixel), or None when the font hasn't been built."""
    try:
        data = open(os.path.join(ROOT, "build", "FONT.BIN"), "rb").read()
    except OSError:
        return None
    if data[:2] != b"FN":
        return None
    first, count = data[2], data[3]
    out = []
    for c in range(count):
        g = data[4 + 32 * c:4 + 32 * c + 32]
        rows = []
        for r in range(8):
            bits = 0
            for b in g[4 * r:4 * r + 4]:
                bits = (bits << 2) | ((b >> 4) == 0xF) << 1 | ((b & 15) == 0xF)
            rows.append(bits)
        out.append(rows)
    return {"first": first, "glyphs": out}


def title_rows():
    """TITLE.BIN glyphs (docs/text.md) as 64 lists of rows, each a string of
    colour index hex digits ('0' = transparent; a blank glyph is None), plus
    the RGB of each index (tools/font.py PALETTE); None when not built."""
    try:
        data = open(os.path.join(ROOT, "build", "TITLE.BIN"), "rb").read()
    except OSError:
        return None
    if data[:2] != b"TF":
        return None
    import font as fontpy
    first, count, wbytes, h = data[2], data[3], data[4], data[5]
    out = []
    for c in range(count):
        off = int.from_bytes(data[6 + 2 * c:8 + 2 * c], "little")
        if not off:
            out.append(None)
            continue
        rows = []
        for r in range(h):
            line = ""
            for wd in range(wbytes // 2):
                p = off + (r * (wbytes // 2) + wd) * 4
                for b in data[p + 2:p + 4]:
                    line += f"{b >> 4:x}{b & 15:x}"
            rows.append(line)
        out.append(rows)
    return {"first": first, "adv": fontpy.TITLE_ADV, "glyphs": out,
            "palette": ["#%02x%02x%02x" % c for c in fontpy.PALETTE]}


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
            # the engine shifts the frame clock (speed - 1) times
            pose = PINGPONG[(f["n"] >> max(si["anim_speed"] - 1, 0)) & 7]
            pd = si.get("anim_depths", 0)
            if pd:                       # per-depth poses: always animating
                fi = sprites.still_frame(si["type"], o["depth"])
                if min(o["depth"], si["depths"] - 1) < pd:
                    fi += pose
            elif si["anim"] and (o["depth"] == 0 or o.get("open")):
                fi = pose
            else:
                fi = si["anim"] + min(o["depth"], si["depths"] - 1)
            _, w, h = si["frames"][fi]
            box = levelsim.project(o, ((h, w // 2), si["fly"]))
            # [slot, nature, x, alt, z, depth, open, frame, col, row] (col/row None = off)
            objs.append([o["slot"], o["nature"], o["x"], o["alt"], o["z"], o["depth"],
                         o.get("open", 0), fi] + (list(box[:2]) if box else [None, None]))
        # text: [row, byte column, colour, string] per message on screen
        texts = [[t["row"], t["col"], t["colour"], t["text"], t["font"] == "title"]
                     for t in f["text"]]
        out.append([f["step"], f["speed"], f["theme"], f["events"], objs, texts,
                    f["backdrop"]])
    events = sorted(({"dist": e.get("dist", 0), "op": e.get("op")}
                     for e in src.get("events", [])), key=lambda e: e["dist"])
    return {"frames": out, "sprites": {str(k): v for k, v in info.items()},
            "events": events, "size": len(data), "font": font_rows(), "title": title_rows()}


# ---------------------------------------------------------------- sprite tool

def png_data_url(rows):
    """Frame rows (colour indices) -> PNG data URL at game size."""
    from PIL import Image
    h, w = len(rows), len(rows[0])
    im = Image.new("RGBA", (w, h))
    im.putdata([(0, 0, 0, 0) if c == sprites.CLEAR or GAME_PAL[c] is None else rgb(GAME_PAL[c])
                for row in rows for c in row])
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def sprite_list():
    """{"types": [...], "palette": {"1": "#000000", ...}} for the sprite tool."""
    out = []
    for name, t in sprites.registry().items():
        f0 = t["frames"][sprites.still_frame(t, 0)]
        drawn = "source_frames" in t or (t.get("kind") == "scenery" and os.path.exists(spr_path(t)))
        out.append({"name": name, "kind": t.get("kind", "enemy"), "file": t["file"], "drawn": drawn,
                    "depths": t["depths"], "anim": t["anim_frames"], "flags": t["flags"],
                    "size": [2 * f0["bytes"], f0["rows"]], "frames": len(t["frames"]),
                    "imported": "source_frames" in t, "source": t.get("source_image"),
                    "anim_speed": t["anim_speed"], "anim_depths": t.get("anim_depths", 0)})
    pal = {f"{i:X}": "#%02x%02x%02x" % c for i, c in sprites.PALETTE.items()}
    return {"types": out, "palette": pal, "shared": {f"{k:X}": v for k, v in sprites.SHARED.items()},
            "decalage": sprites.DECALAGE}


def sprite_source(name):
    """The image an imported type was made from (if it's in the repo)."""
    t = sprites.registry()[name]
    p = os.path.normpath(os.path.join(ROOT, t.get("source_image") or ""))
    if not t.get("source_image") or not p.startswith(ROOT + os.sep) or not os.path.isfile(p):
        raise ValueError("no source image for " + name)
    ext = os.path.splitext(p)[1].lower()
    mime = {v: k for k, v in IMAGE_EXT.items()}.get(ext, "image/png")
    return open(p, "rb").read(), mime


def sprite_frames(name):
    """An existing type's frames: PNG data URLs for imported types, sizes
    for the others (FTA types are not drawn here)."""
    t = sprites.registry()[name]
    rows = None
    if "source_frames" in t:
        rows = [sprites.read_frame_png(p) for p in sprites.frame_paths(t)]
    elif t.get("kind") == "scenery" and os.path.exists(spr_path(t)):
        u = sprites.unpack(open(spr_path(t), "rb").read())
        rows = []
        for f in u["frames"]:
            b = u["data"][f["offset"]:f["offset"] + f["rows"] * f["bytes"]]
            rows.append([[n for v in b[r * f["bytes"]:(r + 1) * f["bytes"]] for n in (v >> 4, v & 15)]
                         for r in range(f["rows"])])
    frames = []
    for i, f in enumerate(t["frames"]):
        frames.append({"w": 2 * f["bytes"], "h": f["rows"],
                       "png": png_data_url(rows[i]) if rows else None})
    return {"type": t, "frames": frames}


IMAGE_EXT = {"image/png": ".png", "image/gif": ".gif", "image/jpeg": ".jpg",
             "image/bmp": ".bmp", "image/webp": ".webp"}


def save_upload(data_url, path_noext):
    head, _, b64 = data_url.partition(",")
    mime = head[5:].split(";")[0]
    if mime not in IMAGE_EXT:
        raise ValueError(f"unsupported image type {mime or '?'} (PNG, GIF, JPEG, BMP, WebP)")
    path = path_noext + IMAGE_EXT[mime]
    with open(path, "wb") as f:
        f.write(base64.b64decode(b64))
    return path


def import_opts(req):
    o = {"width": int(req.get("width") or 64), "kind": req.get("kind", "enemy"),
         "anim_speed": int(req.get("anim_speed") or 2)}
    ad = req.get("anim_depths", "auto")
    o["anim_depths"] = ad if ad in ("auto", None) else int(ad)
    if o["anim_depths"] is None:
        o["anim_depths"] = "auto"
    if req.get("height"):
        o["height"] = int(req["height"])
    if req.get("depths"):
        o["depths"] = int(req["depths"])
    if req.get("flags") is not None:
        o["flags"] = list(req["flags"])
    if req.get("key"):
        o["key"] = req["key"].lstrip("#")
    if req.get("colours"):
        o["colours"] = [int(c, 16) for c in req["colours"]]
    if req.get("file"):
        o["file"] = req["file"]
    return o


def sprite_import(req, save):
    """Preview (save=False: nothing written) or save an import. The images
    come as data URLs; saved ones go to sprites/src/<name>[_b,_c...]."""
    name = req.get("name", "")
    if not req.get("image"):
        raise ValueError("choose an image")
    tmp = tempfile.mkdtemp(prefix="sprimport")
    try:
        base = os.path.join(sprites.SPRITE_DIR, "src", name) if save else os.path.join(tmp, "a")
        if save:
            if not name.isidentifier() or name != name.lower():
                raise ValueError("name: lowercase letters, digits and _")
            exists = os.path.exists(os.path.join(sprites.SPRITE_DIR, name + ".json"))
            if exists and not req.get("force"):
                raise ValueError(f"sprite type '{name}' exists: tick 'replace' to overwrite it")
            os.makedirs(os.path.dirname(base), exist_ok=True)
        image = save_upload(req["image"], base)
        anim = [save_upload(a, f"{base}_{chr(98 + i)}") for i, a in enumerate(req.get("anim") or [])]
        opts = import_opts(req)
        if save:
            buf = io.StringIO()
            old, sys.stdout = sys.stdout, buf
            try:
                sprites.import_image(name, image, anim=anim, force=True, **opts)
            finally:
                sys.stdout = old
            _atlas.pop(name, None)
        t, frames, spr = sprites.plan_import(name or "preview", image, anim=anim, **opts)
        code = sprites.code_estimate(spr, frames)
        return {"type": t, "frames": [{"w": len(f[0]), "h": len(f), "png": png_data_url(f)}
                                      for f in frames],
                "report": sprites.report_lines(t, frames, spr), "packed": len(spr),
                "packed_max": sprites.SPR_MAX_BYTES, "code": code, "code_max": sprites.SLOT_CODE,
                "saved": save}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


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
            if u.path in ("/sprites", "/sprites.html"):
                return self.send(200, open(os.path.join(HERE, "sprites.html"), "rb").read(),
                                 "text/html; charset=utf-8")
            if u.path == "/api/sprites":
                return self.send(200, sprite_list())
            if u.path == "/api/sprites/source":
                data, mime = sprite_source(q.get("name", [""])[0])
                return self.send(200, data, mime)
            if u.path == "/api/sprites/frames":
                return self.send(200, sprite_frames(q.get("name", [""])[0]))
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
            if u.path.startswith("/api/backdrop/") and u.path.endswith(".png"):
                png = backdrop_png(u.path[len("/api/backdrop/"):-4])
                if png is None:
                    return self.send(404, {"error": "no backdrop"})
                return self.send(200, png, "image/png")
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
            if u.path in ("/api/sprites/plan", "/api/sprites/save"):
                return self.send(200, sprite_import(json.loads(text),
                                                    u.path.endswith("save")))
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
        except (levelc.LevelError, sprites.SpriteError, KeyError, ValueError) as e:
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
