#!/usr/bin/env python3
"""Combined Wave/Path/Level editor for Space Harrier GS.

Usage: python3 tools/wave_editor.py [--import App.Main.s]

Two tabs:
  - Path: design enemy movement patterns (top-down + altitude views)
  - Level: timeline for scenery placement + enemy wave timing

Can import existing path data from assembly source.
"""

import tkinter as tk
from tkinter import ttk, filedialog
import json
import os
import re

# ================================================================
# Game constants
# ================================================================
DECALAGE_Y = [40, 32, 26, 22, 18, 15, 13, 11, 9, 7, 6, 5, 4, 3, 2, 1]
MAX_DEPTH = 14
FRAMES_PER_SEC = 15

# Enemy types
ENEMY_TYPES = {
    'Ship':    {'code': 0x83, 'label': 'SHIP_NATURE',    'base': 92,  'depths': 15, 'anim': 0, 'speed': 0},
    'Robot':   {'code': 0x84, 'label': 'ROBOT_NATURE',   'base': 116, 'depths': 15, 'anim': 0, 'speed': 0},
    'Trident': {'code': 0x85, 'label': 'TRIDENT_NATURE', 'base': 107, 'depths': 9,  'anim': 3, 'speed': 2},
}
ENEMY_TYPE_NAMES = list(ENEMY_TYPES.keys())

# Scenery types
SCENERY_TYPES = {
    'Tree': {'nature': 0, 'color': '#22aa44', 'char': 'T'},
    'Rock': {'nature': 1, 'color': '#8888aa', 'char': 'R'},
    'Bush': {'nature': 2, 'color': '#44bb66', 'char': 'B'},
}

# Path editor constants
PATH_W = 1050
PATH_H = 480
ALT_H = 280
MARGIN = 60
WORLD_H_MIN = -200
WORLD_H_MAX = 200
ALT_MAX = 0xFF

# Level editor constants
LEVEL_W = 1050
LEVEL_H = 420
HORI_MIN = -80
HORI_MAX = 80

FONT = ('Courier', 13)
FONT_SM = ('Courier', 11)
FONT_LG = ('Courier', 14)

COLORS = ['#ff4444', '#44cc44', '#4488ff', '#ffcc00']


# ================================================================
# Shared data model
# ================================================================
class WaveData:
    """A named enemy wave: type, path waypoints, stagger, animation."""
    def __init__(self, name='Wave_1', etype='Ship'):
        self.name = name
        self.etype = etype
        self.waypoints = []  # list of {'hori', 'depth', 'alt'}
        self.stagger = [0, 3, 6, 9]
        self.fps = 5  # frames between waypoints
        self.num_enemies = 4
        self.anim_frames = ENEMY_TYPES[etype]['anim']
        self.anim_speed = ENEMY_TYPES[etype]['speed']

    def to_dict(self):
        return {
            'name': self.name, 'etype': self.etype,
            'waypoints': self.waypoints, 'stagger': self.stagger,
            'fps': self.fps, 'num_enemies': self.num_enemies,
            'anim_frames': self.anim_frames, 'anim_speed': self.anim_speed,
        }

    @staticmethod
    def from_dict(d):
        w = WaveData(d.get('name', 'Wave'), d.get('etype', 'Ship'))
        w.waypoints = d.get('waypoints', [])
        w.stagger = d.get('stagger', [0, 3, 6, 9])
        w.fps = d.get('fps', 5)
        w.num_enemies = d.get('num_enemies', 4)
        w.anim_frames = d.get('anim_frames', 0)
        w.anim_speed = d.get('anim_speed', 0)
        return w

    def interpolate(self):
        """Interpolate waypoints into per-frame positions."""
        wps = self.waypoints
        if len(wps) < 2:
            return list(wps)
        frames = []
        for i in range(len(wps) - 1):
            w0, w1 = wps[i], wps[i + 1]
            for f in range(self.fps):
                t = f / self.fps
                frames.append({
                    'hori': w0['hori'] + (w1['hori'] - w0['hori']) * t,
                    'depth': round(w0['depth'] + (w1['depth'] - w0['depth']) * t),
                    'alt': round(w0['alt'] + (w1['alt'] - w0['alt']) * t),
                })
        frames.append({'hori': wps[-1]['hori'], 'depth': wps[-1]['depth'], 'alt': wps[-1]['alt']})
        return frames

    def to_deltas(self):
        """Convert to (dHori, dDepth, altitude) per frame."""
        frames = self.interpolate()
        deltas = []
        for i in range(1, len(frames)):
            dh = max(-128, min(127, round(frames[i]['hori'] - frames[i - 1]['hori'])))
            dd = max(-128, min(127, frames[i]['depth'] - frames[i - 1]['depth']))
            alt = max(0, min(255, frames[i]['alt']))
            deltas.append((dh, dd, alt))
        return deltas

    def export_asm(self):
        """Export this wave's path as Merlin32 assembly."""
        deltas = self.to_deltas()
        if not deltas:
            return "; (no path data)"

        max_stag = max(self.stagger[:self.num_enemies]) if self.stagger else 0
        total = len(deltas) + max_stag
        first_wp = self.waypoints[0]
        pad_alt = first_wp['alt']

        lines = []
        lines.append(f"; Path: {self.name} ({self.etype})")
        lines.append(f"; {len(deltas)} frames + {max_stag} stagger = {total} total")
        lines.append(f"{self.name}")
        lines.append(f"            dfb    {total}               ; numFrames")

        if max_stag > 0:
            for i in range(max_stag):
                lines.append(f"            dfb    0,0,${pad_alt:02X}          ; pad {i}")

        for i, (dh, dd, alt) in enumerate(deltas):
            lines.append(
                f"            dfb    ${dh & 0xFF:02X},${dd & 0xFF:02X},${alt:02X}"
                f"      ; fr {i + max_stag}: dH={dh:+d} dD={dd:+d}")

        # Stagger table
        lines.append(f"")
        lines.append(f"Stagger_{self.name}")
        for i in range(self.num_enemies):
            sv = self.stagger[i] if i < len(self.stagger) else 0
            start = max_stag - sv
            lines.append(f"            da     {start}               ; enemy {i}")

        # ShapeInfo
        einfo = ENEMY_TYPES[self.etype]
        lines.append(f"")
        lines.append(f"; ShapeInfo: da {einfo['base']},{self.anim_frames}*256+{einfo['depths']},{self.anim_speed}")

        return "\n".join(lines)


# ================================================================
# Import from assembly
# ================================================================
def import_path_from_asm(source_text, path_label):
    """Parse a Path_* table from assembly source, return WaveData."""
    # Find the label and extract dfb lines
    pattern = re.compile(
        rf'^{re.escape(path_label)}\s*$', re.MULTILINE)
    match = pattern.search(source_text)
    if not match:
        return None

    pos = match.end()
    lines = source_text[pos:].split('\n')

    # First dfb = numFrames
    num_frames = None
    frame_data = []  # (dHori, dDepth, alt) raw bytes

    for line in lines:
        line = line.strip()
        if not line or line.startswith(';'):
            continue
        # Stop at next label (non-indented, no leading space)
        if line and not line[0].isspace() and not line.startswith('dfb') and not line.startswith('da'):
            # Check if it's a new label
            if re.match(r'^[A-Za-z_]', line) and 'dfb' not in line.lower():
                break

        # Parse dfb
        m = re.match(r'dfb\s+(.+?)(?:\s*;.*)?$', line, re.IGNORECASE)
        if not m:
            continue

        values_str = m.group(1)
        values = []
        for v in values_str.split(','):
            v = v.strip()
            if v.startswith('$'):
                values.append(int(v[1:], 16))
            else:
                try:
                    values.append(int(v))
                except ValueError:
                    continue

        if num_frames is None and len(values) == 1:
            num_frames = values[0]
            continue

        # Pack values into triples
        for val in values:
            frame_data.append(val)

    if not frame_data or num_frames is None:
        return None

    # Group into triples: (dHori, dDepth, alt)
    triples = []
    for i in range(0, len(frame_data) - 2, 3):
        triples.append((frame_data[i], frame_data[i + 1], frame_data[i + 2]))

    # Reconstruct absolute positions from deltas
    # Start at hori=0, depth=10, alt from first frame
    hori = 0.0
    depth = 10
    waypoints = [{'hori': 0, 'depth': depth, 'alt': triples[0][2]}]

    positions = []
    for dh, dd, alt in triples:
        # Sign-extend
        if dh > 127:
            dh -= 256
        if dd > 127:
            dd -= 256
        hori += dh
        depth += dd
        depth = max(0, min(14, depth))
        positions.append({'hori': round(hori), 'depth': depth, 'alt': alt})

    # Sample waypoints (every N frames to avoid too many points)
    step = max(1, len(positions) // 8)
    waypoints = [positions[0]]
    for i in range(step, len(positions) - 1, step):
        waypoints.append(positions[i])
    waypoints.append(positions[-1])

    wave = WaveData(name=path_label, etype='Ship')
    wave.waypoints = waypoints
    wave.fps = step
    return wave


def import_stagger_from_asm(source_text, label):
    """Parse a PathStagger/Stagger_* table."""
    pattern = re.compile(rf'^{re.escape(label)}\s*$', re.MULTILINE)
    match = pattern.search(source_text)
    if not match:
        return None
    pos = match.end()
    lines = source_text[pos:].split('\n')
    values = []
    for line in lines:
        line = line.strip()
        if not line or line.startswith(';'):
            continue
        if re.match(r'^[A-Za-z_]', line):
            break
        m = re.match(r'da\s+(\d+)', line, re.IGNORECASE)
        if m:
            values.append(int(m.group(1)))
    return values if values else None


def find_all_paths(source_text):
    """Find all Path_* labels in assembly source."""
    return re.findall(r'^(Path_\w+)\s*$', source_text, re.MULTILINE)


# ================================================================
# Path Tab
# ================================================================
class PathTab:
    def __init__(self, parent, app):
        self.app = app
        self.frame = ttk.Frame(parent)
        self.selected_wp = None
        self.dragging = False
        self._alt_dragging = None
        self.animating = False
        self._build_ui()

    def _build_ui(self):
        main = ttk.Frame(self.frame)
        main.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        left = ttk.Frame(main)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Top-down canvas
        self.canvas = tk.Canvas(left, width=PATH_W, height=PATH_H,
                                bg='#111122', highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Button-1>', self._on_click)
        self.canvas.bind('<B1-Motion>', self._on_drag)
        self.canvas.bind('<ButtonRelease-1>', self._on_release)
        self.canvas.bind('<Button-2>', self._on_right_click)
        self.canvas.bind('<Button-3>', self._on_right_click)

        # Altitude canvas
        self.alt_canvas = tk.Canvas(left, width=PATH_W, height=ALT_H,
                                    bg='#0e0e1a', highlightthickness=0)
        self.alt_canvas.pack(fill=tk.X)
        self.alt_canvas.bind('<Button-1>', self._alt_click)
        self.alt_canvas.bind('<B1-Motion>', self._alt_drag)
        self.alt_canvas.bind('<ButtonRelease-1>', self._alt_release)

        # ---- Right panel ----
        panel = ttk.Frame(main, width=220)
        panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))

        # Wave selector
        ttk.Label(panel, text="Wave:", font=('Helvetica', 12, 'bold')).pack(anchor=tk.W)
        self.wave_combo = ttk.Combobox(panel, state='readonly', width=18)
        self.wave_combo.pack(anchor=tk.W, fill=tk.X)
        self.wave_combo.bind('<<ComboboxSelected>>', lambda *_: self._on_wave_change())

        f_new = ttk.Frame(panel)
        f_new.pack(fill=tk.X, pady=2)
        ttk.Button(f_new, text="New", command=self._new_wave, width=6).pack(side=tk.LEFT)
        ttk.Button(f_new, text="Delete", command=self._del_wave, width=6).pack(side=tk.LEFT, padx=4)
        ttk.Button(f_new, text="Rename", command=self._rename_wave, width=6).pack(side=tk.LEFT)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Enemy type
        ttk.Label(panel, text="Enemy type:").pack(anchor=tk.W)
        self.etype_var = tk.StringVar(value='Ship')
        ttk.OptionMenu(panel, self.etype_var, 'Ship', *ENEMY_TYPE_NAMES,
                        command=lambda *_: self._on_etype()).pack(anchor=tk.W, fill=tk.X)

        # Animation
        f_anim = ttk.Frame(panel)
        f_anim.pack(anchor=tk.W, fill=tk.X, pady=(4, 0))
        ttk.Label(f_anim, text="Anim:").pack(side=tk.LEFT)
        self.anim_var = tk.IntVar(value=0)
        ttk.Spinbox(f_anim, from_=0, to=8, textvariable=self.anim_var, width=3).pack(side=tk.LEFT)
        ttk.Label(f_anim, text="Spd:").pack(side=tk.LEFT, padx=(8, 0))
        self.aspeed_var = tk.IntVar(value=0)
        ttk.Spinbox(f_anim, from_=0, to=5, textvariable=self.aspeed_var, width=3).pack(side=tk.LEFT)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Frames per segment
        ttk.Label(panel, text="Frames/segment:").pack(anchor=tk.W)
        self.fps_var = tk.IntVar(value=5)
        ttk.Spinbox(panel, from_=1, to=30, textvariable=self.fps_var,
                     width=5, command=self._on_param_change).pack(anchor=tk.W)

        # Altitude slider
        ttk.Label(panel, text="New WP altitude:").pack(anchor=tk.W, pady=(8, 0))
        self.alt_var = tk.IntVar(value=80)
        ttk.Scale(panel, from_=0, to=128, variable=self.alt_var,
                  orient=tk.HORIZONTAL).pack(fill=tk.X)
        self.alt_label = ttk.Label(panel, text="$50")
        self.alt_label.pack(anchor=tk.W)
        def _snap(*_):
            v = self.alt_var.get()
            s = round(v / 8) * 8
            if s != v:
                self.alt_var.set(s)
            self.alt_label.configure(text=f"${s & 0xFF:02X}")
        self.alt_var.trace_add('write', _snap)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Enemies & stagger
        f_ne = ttk.Frame(panel)
        f_ne.pack(anchor=tk.W, fill=tk.X)
        ttk.Label(f_ne, text="Enemies:").pack(side=tk.LEFT)
        self.nenem_var = tk.IntVar(value=4)
        ttk.Spinbox(f_ne, from_=1, to=4, textvariable=self.nenem_var, width=3).pack(side=tk.LEFT)

        ttk.Label(panel, text="Stagger:").pack(anchor=tk.W, pady=(4, 0))
        self.stagger_vars = []
        for i in range(4):
            f = ttk.Frame(panel)
            f.pack(anchor=tk.W)
            ttk.Label(f, text=f"E{i + 1}:").pack(side=tk.LEFT)
            sv = tk.IntVar(value=i * 3)
            self.stagger_vars.append(sv)
            ttk.Spinbox(f, from_=0, to=60, textvariable=sv, width=4).pack(side=tk.LEFT)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Buttons
        ttk.Button(panel, text="Preview", command=self._preview).pack(fill=tk.X, pady=2)
        ttk.Button(panel, text="Stop", command=self._stop).pack(fill=tk.X, pady=2)
        ttk.Button(panel, text="Clear path", command=self._clear).pack(fill=tk.X, pady=2)

        self.info_var = tk.StringVar(value="Select a wave or create new.")
        ttk.Label(panel, textvariable=self.info_var, wraplength=200,
                  foreground='gray').pack(anchor=tk.W, pady=(10, 0))

    # ---- Wave management ----
    def refresh_wave_list(self):
        names = [w.name for w in self.app.waves]
        self.wave_combo['values'] = names
        if names and not self.wave_combo.get():
            self.wave_combo.set(names[0])

    def _get_wave(self):
        name = self.wave_combo.get()
        for w in self.app.waves:
            if w.name == name:
                return w
        return None

    def _on_wave_change(self):
        w = self._get_wave()
        if w:
            self.etype_var.set(w.etype)
            self.fps_var.set(w.fps)
            self.nenem_var.set(w.num_enemies)
            self.anim_var.set(w.anim_frames)
            self.aspeed_var.set(w.anim_speed)
            for i in range(4):
                self.stagger_vars[i].set(w.stagger[i] if i < len(w.stagger) else 0)
        self._draw()
        self._draw_alt()

    def _save_to_wave(self):
        w = self._get_wave()
        if w:
            w.etype = self.etype_var.get()
            w.fps = self.fps_var.get()
            w.num_enemies = self.nenem_var.get()
            w.anim_frames = self.anim_var.get()
            w.anim_speed = self.aspeed_var.get()
            w.stagger = [self.stagger_vars[i].get() for i in range(4)]

    def _new_wave(self):
        n = len(self.app.waves) + 1
        w = WaveData(name=f"Path_Wave{n}", etype=self.etype_var.get())
        self.app.waves.append(w)
        self.refresh_wave_list()
        self.wave_combo.set(w.name)
        self._on_wave_change()

    def _del_wave(self):
        w = self._get_wave()
        if w:
            self.app.waves.remove(w)
            self.refresh_wave_list()
            if self.app.waves:
                self.wave_combo.set(self.app.waves[0].name)
            self._on_wave_change()

    def _rename_wave(self):
        w = self._get_wave()
        if not w:
            return
        dlg = tk.Toplevel(self.frame)
        dlg.title("Rename Wave")
        dlg.geometry("300x80")
        var = tk.StringVar(value=w.name)
        ttk.Entry(dlg, textvariable=var, width=25).pack(pady=10)
        def do_rename():
            w.name = var.get()
            self.refresh_wave_list()
            self.wave_combo.set(w.name)
            dlg.destroy()
        ttk.Button(dlg, text="OK", command=do_rename).pack()

    def _on_etype(self):
        einfo = ENEMY_TYPES.get(self.etype_var.get(), {})
        self.anim_var.set(einfo.get('anim', 0))
        self.aspeed_var.set(einfo.get('speed', 0))
        self._save_to_wave()

    def _on_param_change(self):
        self._save_to_wave()
        self._draw()
        self._draw_alt()

    def _clear(self):
        w = self._get_wave()
        if w:
            w.waypoints = []
        self._draw()
        self._draw_alt()

    # ---- Coordinate conversion ----
    def _w2c(self, hori, depth):
        cx = MARGIN + (hori - WORLD_H_MIN) / (WORLD_H_MAX - WORLD_H_MIN) * (PATH_W - 2 * MARGIN)
        cy = MARGIN + (MAX_DEPTH - depth) / MAX_DEPTH * (PATH_H - 2 * MARGIN)
        return cx, cy

    def _c2w(self, cx, cy):
        hori = WORLD_H_MIN + (cx - MARGIN) / (PATH_W - 2 * MARGIN) * (WORLD_H_MAX - WORLD_H_MIN)
        depth = MAX_DEPTH - (cy - MARGIN) / (PATH_H - 2 * MARGIN) * MAX_DEPTH
        depth = max(0, min(MAX_DEPTH, round(depth)))
        hori = max(WORLD_H_MIN, min(WORLD_H_MAX, round(hori / 8) * 8))
        return hori, depth

    def _alt_y(self, alt):
        m = 20
        return m + (1 - alt / ALT_MAX) * (ALT_H - 2 * m)

    def _alt_y2v(self, y):
        m = 20
        return max(0, min(ALT_MAX, round(round(
            (1 - (y - m) / (ALT_H - 2 * m)) * ALT_MAX) / 8) * 8))

    def _alt_wp_x(self, idx, total):
        if total <= 1:
            return MARGIN + (PATH_W - 2 * MARGIN) // 2
        return MARGIN + idx / (total - 1) * (PATH_W - 2 * MARGIN)

    # ---- Drawing ----
    def _draw(self):
        c = self.canvas
        c.delete('all')

        # Grid
        for h in range(WORLD_H_MIN, WORLD_H_MAX + 1, 32):
            x, y1 = self._w2c(h, 0)
            _, y2 = self._w2c(h, MAX_DEPTH)
            if h == 0:
                c.create_line(x, y1, x, y2, fill='#444477', dash=(4, 4))
            else:
                c.create_line(x, y1, x, y2, fill='#1a1a33')

        for d in range(MAX_DEPTH + 1):
            x1, y = self._w2c(WORLD_H_MIN, d)
            x2, _ = self._w2c(WORLD_H_MAX, d)
            color = '#333366' if d % 5 != 0 else '#555599'
            c.create_line(x1, y, x2, y, fill=color)
            c.create_text(MARGIN - 8, y, text=str(d), anchor=tk.E,
                          fill='#8888aa', font=FONT_SM)

        c.create_text(PATH_W // 2, 15, text="Horizontal (left/right)",
                      fill='#8888aa', font=FONT)
        c.create_text(15, PATH_H // 2, text="Depth", angle=90,
                      fill='#8888aa', font=FONT)

        w = self._get_wave()
        if not w:
            return

        wps = w.waypoints
        color = COLORS[0]

        # Interpolated line
        if len(wps) > 1:
            frames = w.interpolate()
            pts = []
            for f in frames:
                cx, cy = self._w2c(f['hori'], f['depth'])
                pts.extend([cx, cy])
            if len(pts) >= 4:
                c.create_line(pts, fill=color, width=2)

        # Waypoints
        for i, wp in enumerate(wps):
            cx, cy = self._w2c(wp['hori'], wp['depth'])
            alt_scale = 4 + wp['alt'] / 12
            r = int(alt_scale)
            c.create_oval(cx - r, cy - r, cx + r, cy + r,
                          fill=color, outline='white', width=2)
            c.create_text(cx, cy - r - 8,
                          text=f"{i} (d{wp['depth']} a${wp['alt']:02X})",
                          fill=color, font=FONT)

    def _draw_alt(self):
        c = self.alt_canvas
        c.delete('all')
        m = 20

        for a in range(0, ALT_MAX + 1, 0x08):
            y = self._alt_y(a)
            if a % 0x20 == 0:
                c.create_line(MARGIN, y, PATH_W - MARGIN, y, fill='#222244')
                c.create_text(MARGIN - 8, y, text=f"${a:02X}", anchor=tk.E,
                              fill='#6666aa', font=FONT_SM)
            else:
                c.create_line(MARGIN, y, PATH_W - MARGIN, y, fill='#181830')

        y0 = self._alt_y(0)
        c.create_line(MARGIN, y0, PATH_W - MARGIN, y0, fill='#445544', dash=(3, 3))

        c.create_text(PATH_W // 2, 10, text="Altitude",
                      fill='#8888aa', font=FONT)

        w = self._get_wave()
        if not w or not w.waypoints:
            return

        wps = w.waypoints
        n = len(wps)
        color = COLORS[0]

        if n > 1:
            pts = []
            for i, wp in enumerate(wps):
                pts.extend([self._alt_wp_x(i, n), self._alt_y(wp['alt'])])
            c.create_line(pts, fill=color, width=2)

        for i, wp in enumerate(wps):
            x = self._alt_wp_x(i, n)
            y = self._alt_y(wp['alt'])
            c.create_oval(x - 7, y - 7, x + 7, y + 7,
                          fill=color, outline='white', width=2)
            c.create_text(x, y - 12, text=f"${wp['alt']:02X}",
                          fill=color, font=FONT)

    # ---- Interaction ----
    def _find_wp(self, cx, cy, threshold=14):
        w = self._get_wave()
        if not w:
            return None
        for i, wp in enumerate(w.waypoints):
            wx, wy = self._w2c(wp['hori'], wp['depth'])
            if abs(cx - wx) < threshold and abs(cy - wy) < threshold:
                return i
        return None

    def _on_click(self, event):
        idx = self._find_wp(event.x, event.y)
        if idx is not None:
            self.selected_wp = idx
            self.dragging = True
            return
        w = self._get_wave()
        if not w:
            return
        hori, depth = self._c2w(event.x, event.y)
        w.waypoints.append({'hori': hori, 'depth': depth, 'alt': self.alt_var.get()})
        self._save_to_wave()
        self._draw()
        self._draw_alt()

    def _on_drag(self, event):
        if self.dragging and self.selected_wp is not None:
            w = self._get_wave()
            if w and self.selected_wp < len(w.waypoints):
                hori, depth = self._c2w(event.x, event.y)
                w.waypoints[self.selected_wp]['hori'] = hori
                w.waypoints[self.selected_wp]['depth'] = depth
                self._draw()
                self._draw_alt()

    def _on_release(self, event):
        self.dragging = False
        self.selected_wp = None

    def _on_right_click(self, event):
        idx = self._find_wp(event.x, event.y)
        if idx is not None:
            w = self._get_wave()
            if w:
                w.waypoints.pop(idx)
                self._draw()
                self._draw_alt()

    def _alt_click(self, event):
        w = self._get_wave()
        if not w:
            return
        n = len(w.waypoints)
        for i, wp in enumerate(w.waypoints):
            x = self._alt_wp_x(i, n)
            y = self._alt_y(wp['alt'])
            if abs(event.x - x) < 14 and abs(event.y - y) < 14:
                self._alt_dragging = i
                return
        self._alt_dragging = None

    def _alt_drag(self, event):
        if self._alt_dragging is not None:
            w = self._get_wave()
            if w and self._alt_dragging < len(w.waypoints):
                w.waypoints[self._alt_dragging]['alt'] = self._alt_y2v(event.y)
                self._draw()
                self._draw_alt()

    def _alt_release(self, event):
        self._alt_dragging = None

    # ---- Preview ----
    def _preview(self):
        if self.animating:
            return
        w = self._get_wave()
        if not w or len(w.waypoints) < 2:
            return
        self.animating = True
        frames = w.interpolate()
        max_stag = max(w.stagger[:w.num_enemies])
        total = len(frames) + max_stag + 5

        def step(fn):
            if not self.animating:
                self.canvas.delete('anim')
                return
            self.canvas.delete('anim')
            for ei in range(w.num_enemies):
                fi = fn - (max_stag - w.stagger[ei])
                if fi < 0 or fi >= len(frames):
                    continue
                f = frames[fi]
                cx, cy = self._w2c(f['hori'], f['depth'])
                r = 4 + (MAX_DEPTH - f['depth']) * 0.8
                self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r,
                                        fill=COLORS[ei % 4], outline='white',
                                        width=2, tags='anim')
            if fn < total:
                self.frame.after(80, step, fn + 1)
            else:
                self.canvas.delete('anim')
                self.animating = False

        step(0)

    def _stop(self):
        self.animating = False


# ================================================================
# Level Tab
# ================================================================
class LevelTab:
    def __init__(self, parent, app):
        self.app = app
        self.frame = ttk.Frame(parent)
        self.selected = None
        self.dragging = False
        self.timeline_len = 600
        self._build_ui()

    def _build_ui(self):
        main = ttk.Frame(self.frame)
        main.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        left = ttk.Frame(main)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(left, width=LEVEL_W, height=LEVEL_H,
                                bg='#111122', highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Button-1>', self._on_click)
        self.canvas.bind('<B1-Motion>', self._on_drag)
        self.canvas.bind('<ButtonRelease-1>', self._on_release)
        self.canvas.bind('<Button-2>', self._on_right_click)
        self.canvas.bind('<Button-3>', self._on_right_click)

        self.scroll_var = tk.IntVar(value=0)
        ttk.Scale(left, from_=0, to=400, variable=self.scroll_var,
                  orient=tk.HORIZONTAL,
                  command=lambda *_: self._draw()).pack(fill=tk.X)

        # ---- Right panel ----
        panel = ttk.Frame(main, width=220)
        panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))

        ttk.Label(panel, text="Place:", font=('Helvetica', 12, 'bold')).pack(anchor=tk.W)

        self.type_var = tk.StringVar(value='Tree')

        ttk.Label(panel, text="Scenery:").pack(anchor=tk.W, pady=(4, 0))
        for name in SCENERY_TYPES:
            ttk.Radiobutton(panel, text=name, variable=self.type_var,
                            value=name).pack(anchor=tk.W)

        ttk.Label(panel, text="Enemy waves:").pack(anchor=tk.W, pady=(8, 0))
        # Show available waves from app.waves
        self.wave_rb_frame = ttk.Frame(panel)
        self.wave_rb_frame.pack(anchor=tk.W, fill=tk.X)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        ttk.Button(panel, text="Export Assembly", command=self._export).pack(fill=tk.X, pady=2)
        ttk.Button(panel, text="Clear all events", command=self._clear).pack(fill=tk.X, pady=2)

        self.info_var = tk.StringVar(value="Click timeline to place objects.")
        ttk.Label(panel, textvariable=self.info_var, wraplength=200,
                  foreground='gray').pack(anchor=tk.W, pady=(10, 0))

    def refresh_wave_buttons(self):
        for w in self.wave_rb_frame.winfo_children():
            w.destroy()
        for wave in self.app.waves:
            ttk.Radiobutton(self.wave_rb_frame, text=wave.name,
                            variable=self.type_var,
                            value=f"WAVE:{wave.name}").pack(anchor=tk.W)

    # ---- Coordinates ----
    def _frame_to_x(self, frame):
        off = self.scroll_var.get()
        visible = 200
        return MARGIN + (frame - off) / visible * (LEVEL_W - 2 * MARGIN)

    def _x_to_frame(self, x):
        off = self.scroll_var.get()
        visible = 200
        return max(0, round(off + (x - MARGIN) / (LEVEL_W - 2 * MARGIN) * visible))

    def _hori_to_y(self, hori):
        return MARGIN + (HORI_MAX - hori) / (HORI_MAX - HORI_MIN) * (LEVEL_H - 2 * MARGIN)

    def _y_to_hori(self, y):
        hori = HORI_MAX - (y - MARGIN) / (LEVEL_H - 2 * MARGIN) * (HORI_MAX - HORI_MIN)
        return max(HORI_MIN, min(HORI_MAX, round(hori / 8) * 8))

    # ---- Drawing ----
    def _draw(self):
        c = self.canvas
        c.delete('all')
        off = self.scroll_var.get()

        # Time grid
        for f in range(0, self.timeline_len + 1, 15):
            if f < off or f > off + 200:
                continue
            x = self._frame_to_x(f)
            color = '#555599' if f % 60 == 0 else '#333366'
            c.create_line(x, MARGIN, x, LEVEL_H - MARGIN, fill=color)
            if f % 30 == 0:
                c.create_text(x, MARGIN - 10, text=f"{f / FRAMES_PER_SEC:.0f}s",
                              fill='#8888aa', font=FONT_SM)

        # Hori grid
        for h in range(HORI_MIN, HORI_MAX + 1, 16):
            y = self._hori_to_y(h)
            dash = (4, 4) if h == 0 else ()
            c.create_line(MARGIN, y, LEVEL_W - MARGIN, y,
                          fill='#333366', dash=dash)
            if h % 32 == 0:
                c.create_text(MARGIN - 10, y, text=str(h), anchor=tk.E,
                              fill='#8888aa', font=FONT_SM)

        c.create_text(LEVEL_W // 2, 15, text="Time -->",
                      fill='#8888aa', font=FONT)

        # Events
        for i, ev in enumerate(self.app.events):
            f = ev['frame']
            if f < off or f > off + 200:
                continue
            x = self._frame_to_x(f)
            y = self._hori_to_y(ev['hori'])

            if ev['type'].startswith('WAVE:'):
                wname = ev['type'][5:]
                color = '#ff4444'
                char = 'W'
                label = wname
            else:
                info = SCENERY_TYPES.get(ev['type'], {})
                color = info.get('color', '#888')
                char = info.get('char', '?')
                label = ev['type']

            r = 12 if i == self.selected else 8
            outline = 'white' if i == self.selected else color
            c.create_oval(x - r, y - r, x + r, y + r,
                          fill=color, outline=outline, width=2)
            c.create_text(x, y, text=char, fill='white', font=('Courier', 10, 'bold'))
            if i == self.selected:
                c.create_text(x, y - r - 10, text=f"{label} f={ev['frame']}",
                              fill=color, font=FONT_SM)

        self.info_var.set(f"{len(self.app.events)} events")

    # ---- Interaction ----
    def _find_ev(self, cx, cy, threshold=14):
        for i, ev in enumerate(self.app.events):
            x = self._frame_to_x(ev['frame'])
            y = self._hori_to_y(ev['hori'])
            if abs(cx - x) < threshold and abs(cy - y) < threshold:
                return i
        return None

    def _on_click(self, event):
        idx = self._find_ev(event.x, event.y)
        if idx is not None:
            self.selected = idx
            self.dragging = True
            self._draw()
            return
        frame = self._x_to_frame(event.x)
        hori = self._y_to_hori(event.y)
        self.app.events.append({
            'type': self.type_var.get(),
            'frame': frame,
            'hori': hori,
        })
        self.selected = len(self.app.events) - 1
        self._draw()

    def _on_drag(self, event):
        if self.dragging and self.selected is not None:
            ev = self.app.events[self.selected]
            ev['frame'] = self._x_to_frame(event.x)
            ev['hori'] = self._y_to_hori(event.y)
            self._draw()

    def _on_release(self, event):
        self.dragging = False

    def _on_right_click(self, event):
        idx = self._find_ev(event.x, event.y)
        if idx is not None:
            self.app.events.pop(idx)
            self.selected = None
            self._draw()

    def _clear(self):
        self.app.events = []
        self.selected = None
        self._draw()

    # ---- Export ----
    def _export(self):
        if not self.app.events and not self.app.waves:
            self.info_var.set("Nothing to export.")
            return

        lines = ["; Level script generated by wave_editor.py", ""]

        # Export all wave paths
        for w in self.app.waves:
            lines.append(w.export_asm())
            lines.append("")

        # Export level events
        sorted_evs = sorted(self.app.events, key=lambda e: e['frame'])
        if sorted_evs:
            lines.append("; ---- Level timeline ----")
            lines.append(f"; {len(sorted_evs)} events")
            lines.append("LevelScript")
            lines.append(f"            da     {len(sorted_evs)}     ; event count")
            for ev in sorted_evs:
                if ev['type'].startswith('WAVE:'):
                    wname = ev['type'][5:]
                    lines.append(f"            da     {ev['frame']}     ; frame")
                    lines.append(f"            da     {wname}           ; wave path")
                    lines.append(f"            dfb    ${ev['hori'] & 0xFF:02X}              ; hori offset")
                else:
                    info = SCENERY_TYPES.get(ev['type'], {})
                    lines.append(f"            da     {ev['frame']}     ; frame")
                    lines.append(f"            dfb    {info.get('nature', 0)}               ; {ev['type']}")
                    lines.append(f"            dfb    ${ev['hori'] & 0xFF:02X}              ; hori offset")

        text = "\n".join(lines)

        win = tk.Toplevel(self.frame)
        win.title("Exported Assembly")
        win.geometry("800x600")
        txt = tk.Text(win, font=FONT_LG, bg='#1e1e1e', fg='#d4d4d4',
                      insertbackground='white')
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert('1.0', text)

        self.app.root.clipboard_clear()
        self.app.root.clipboard_append(text)
        self.info_var.set("Exported and copied to clipboard.")


# ================================================================
# Main Application
# ================================================================
class WaveEditorApp:
    def __init__(self, root):
        self.root = root
        root.title("Space Harrier GS — Wave Editor")

        self.waves = []   # list of WaveData
        self.events = []  # level timeline events

        # Menu bar
        menubar = tk.Menu(root)
        root.config(menu=menubar)

        file_menu = tk.Menu(menubar, tearoff=0)
        menubar.add_cascade(label="File", menu=file_menu)
        file_menu.add_command(label="Save Project...", command=self._save)
        file_menu.add_command(label="Load Project...", command=self._load)
        file_menu.add_separator()
        file_menu.add_command(label="Import from Assembly...", command=self._import_asm)
        file_menu.add_separator()
        file_menu.add_command(label="Export All Assembly...", command=self._export_all)

        # Tabs
        self.notebook = ttk.Notebook(root)
        self.notebook.pack(fill=tk.BOTH, expand=True)

        self.path_tab = PathTab(self.notebook, self)
        self.level_tab = LevelTab(self.notebook, self)

        self.notebook.add(self.path_tab.frame, text="  Path  ")
        self.notebook.add(self.level_tab.frame, text="  Level  ")

        self.notebook.bind('<<NotebookTabChanged>>', self._on_tab_change)

        # Create a default wave
        self.waves.append(WaveData("Path_Ships", "Ship"))
        self.path_tab.refresh_wave_list()
        self.path_tab._on_wave_change()

    def _on_tab_change(self, event):
        tab = self.notebook.index(self.notebook.select())
        if tab == 0:
            self.path_tab.refresh_wave_list()
            self.path_tab._on_wave_change()
        elif tab == 1:
            self.level_tab.refresh_wave_buttons()
            self.level_tab._draw()

    # ---- Save/Load ----
    def _save(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("All", "*.*")],
            initialfile="waves.json"
        )
        if path:
            data = {
                'waves': [w.to_dict() for w in self.waves],
                'events': self.events,
            }
            with open(path, 'w') as f:
                json.dump(data, f, indent=2)

    def _load(self):
        path = filedialog.askopenfilename(
            filetypes=[("JSON", "*.json"), ("All", "*.*")]
        )
        if path:
            with open(path) as f:
                data = json.load(f)
            self.waves = [WaveData.from_dict(d) for d in data.get('waves', [])]
            self.events = data.get('events', [])
            self.path_tab.refresh_wave_list()
            if self.waves:
                self.path_tab.wave_combo.set(self.waves[0].name)
                self.path_tab._on_wave_change()

    # ---- Import from assembly ----
    def _import_asm(self):
        path = filedialog.askopenfilename(
            filetypes=[("Assembly", "*.s"), ("All", "*.*")],
            initialdir=os.path.dirname(os.path.dirname(__file__))
        )
        if not path:
            return
        with open(path) as f:
            source = f.read()

        # Find all Path_* labels
        path_labels = find_all_paths(source)
        if not path_labels:
            tk.messagebox.showinfo("Import", "No Path_* labels found in file.")
            return

        # Import each path
        imported = 0
        for label in path_labels:
            wave = import_path_from_asm(source, label)
            if wave:
                # Check for matching stagger table
                for stag_label in [f"Stagger_{label}", f"PathStagger", f"PathStagger_{label}"]:
                    stag = import_stagger_from_asm(source, stag_label)
                    if stag:
                        wave.stagger = stag + [0] * (4 - len(stag))
                        break
                # Don't duplicate
                existing = [w.name for w in self.waves]
                if wave.name not in existing:
                    self.waves.append(wave)
                    imported += 1

        self.path_tab.refresh_wave_list()
        if self.waves:
            self.path_tab.wave_combo.set(self.waves[-1].name)
            self.path_tab._on_wave_change()

        tk.messagebox.showinfo("Import",
                               f"Found {len(path_labels)} paths, imported {imported} new waves.")

    # ---- Export all ----
    def _export_all(self):
        lines = ["; Generated by wave_editor.py", ""]
        for w in self.waves:
            lines.append(w.export_asm())
            lines.append("")

        sorted_evs = sorted(self.events, key=lambda e: e['frame'])
        if sorted_evs:
            lines.append("; ---- Level timeline ----")
            lines.append(f"LevelScript")
            lines.append(f"            da     {len(sorted_evs)}")
            for ev in sorted_evs:
                if ev['type'].startswith('WAVE:'):
                    wname = ev['type'][5:]
                    lines.append(f"            da     {ev['frame']},{wname}")
                    lines.append(f"            dfb    ${ev['hori'] & 0xFF:02X}")
                else:
                    info = SCENERY_TYPES.get(ev['type'], {})
                    lines.append(f"            da     {ev['frame']}")
                    lines.append(f"            dfb    {info.get('nature', 0)},${ev['hori'] & 0xFF:02X}")

        text = "\n".join(lines)
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

        save_path = filedialog.asksaveasfilename(
            defaultextension=".s",
            filetypes=[("Assembly", "*.s"), ("All", "*.*")],
            initialfile="level_data.s"
        )
        if save_path:
            with open(save_path, 'w') as f:
                f.write(text)


def main():
    import sys
    root = tk.Tk()
    root.geometry("1400x850")
    app = WaveEditorApp(root)

    # Auto-import if --import flag
    if len(sys.argv) > 2 and sys.argv[1] == '--import':
        path = sys.argv[2]
        if os.path.exists(path):
            with open(path) as f:
                source = f.read()
            path_labels = find_all_paths(source)
            for label in path_labels:
                wave = import_path_from_asm(source, label)
                if wave:
                    for sl in [f"Stagger_{label}", "PathStagger"]:
                        stag = import_stagger_from_asm(source, sl)
                        if stag:
                            wave.stagger = stag + [0] * (4 - len(stag))
                            break
                    existing = [w.name for w in app.waves]
                    if wave.name not in existing:
                        app.waves.append(wave)
            app.path_tab.refresh_wave_list()
            if app.waves:
                app.path_tab.wave_combo.set(app.waves[-1].name)
                app.path_tab._on_wave_change()

    root.mainloop()


if __name__ == '__main__':
    main()
