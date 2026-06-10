#!/usr/bin/env python3
"""Level editor for Space Harrier GS — scenery placement + enemy wave timing.

Usage: python3 tools/level_editor.py

Timeline view: X = time (frames), Y = horizontal position.
Place scenery objects and enemy waves on a scrolling timeline.
Exports Merlin32 assembly for level scripts.
"""

import tkinter as tk
from tkinter import ttk, filedialog
import json
import os

# Game constants
DECALAGE_Y = [40, 32, 26, 22, 18, 15, 13, 11, 9, 7, 6, 5, 4, 3, 2, 1]
MAX_DEPTH = 14
FRAMES_PER_SEC = 15  # approximate game frame rate

# Canvas
CANVAS_W = 1200
CANVAS_H = 500
MARGIN = 60
TIMELINE_FRAMES = 600  # total frames visible (scrollable)

# Scenery types
SCENERY_TYPES = {
    'Tree':  {'nature': 0, 'color': '#22aa44', 'char': 'T', 'alt': 0,    'depth': 15},
    'Rock':  {'nature': 1, 'color': '#8888aa', 'char': 'R', 'alt': 0x48, 'depth': 7},
    'Bush':  {'nature': 2, 'color': '#44bb66', 'char': 'B', 'alt': 0,    'depth': 15},
}

# Enemy types
ENEMY_TYPES = {
    'Ship':    {'nature': '$83', 'nature_name': 'SHIP_NATURE',    'color': '#ff4444', 'char': 'S'},
    'Robot':   {'nature': '$84', 'nature_name': 'ROBOT_NATURE',   'color': '#ff8800', 'char': 'O'},
    'Trident': {'nature': '$85', 'nature_name': 'TRIDENT_NATURE', 'color': '#cc44ff', 'char': 'D'},
}

ALL_TYPES = {}
ALL_TYPES.update(SCENERY_TYPES)
ALL_TYPES.update(ENEMY_TYPES)

HORI_MIN = -80
HORI_MAX = 80


class LevelEditor:
    def __init__(self, root):
        self.root = root
        root.title("Space Harrier GS — Level Editor")

        # State: list of placed objects
        # Each: {'type': str, 'frame': int, 'hori': int, 'depth': int, 'alt': int}
        self.objects = []
        self.selected = None
        self.dragging = False
        self.scroll_offset = 0  # frame offset for scrolling

        self._build_ui()
        self._draw()

    def _build_ui(self):
        main = ttk.Frame(self.root)
        main.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Canvas
        left = ttk.Frame(main)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self.canvas = tk.Canvas(left, width=CANVAS_W, height=CANVAS_H,
                                bg='#111122', highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Button-1>', self._on_click)
        self.canvas.bind('<B1-Motion>', self._on_drag)
        self.canvas.bind('<ButtonRelease-1>', self._on_release)
        self.canvas.bind('<Button-2>', self._on_right_click)
        self.canvas.bind('<Button-3>', self._on_right_click)
        self.root.bind('<BackSpace>', self._on_delete)
        self.root.bind('<Delete>', self._on_delete)

        # Scroll bar
        self.scroll_var = tk.IntVar(value=0)
        scroll = ttk.Scale(left, from_=0, to=max(0, TIMELINE_FRAMES - 200),
                           variable=self.scroll_var, orient=tk.HORIZONTAL,
                           command=lambda *_: self._draw())
        scroll.pack(fill=tk.X)

        # Timeline info
        self.time_label = ttk.Label(left, text="Frame: 0 | Time: 0.0s")
        self.time_label.pack(anchor=tk.W)

        # ---- Right panel ----
        panel = ttk.Frame(main, width=240)
        panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))

        # Object type selector
        ttk.Label(panel, text="Place object:", font=('Helvetica', 12, 'bold')).pack(anchor=tk.W)

        self.type_var = tk.StringVar(value='Tree')

        ttk.Label(panel, text="Scenery:", font=('Helvetica', 10)).pack(anchor=tk.W, pady=(8, 0))
        for name in SCENERY_TYPES:
            info = SCENERY_TYPES[name]
            ttk.Radiobutton(panel, text=f"{info['char']} {name}",
                            variable=self.type_var, value=name).pack(anchor=tk.W)

        ttk.Label(panel, text="Enemies:", font=('Helvetica', 10)).pack(anchor=tk.W, pady=(8, 0))
        for name in ENEMY_TYPES:
            info = ENEMY_TYPES[name]
            ttk.Radiobutton(panel, text=f"{info['char']} {name}",
                            variable=self.type_var, value=name).pack(anchor=tk.W)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Depth for new objects
        f_depth = ttk.Frame(panel)
        f_depth.pack(anchor=tk.W, fill=tk.X)
        ttk.Label(f_depth, text="Depth:").pack(side=tk.LEFT)
        self.depth_var = tk.IntVar(value=15)
        ttk.Spinbox(f_depth, from_=0, to=14, textvariable=self.depth_var, width=4).pack(side=tk.LEFT)

        # Altitude for new objects
        f_alt = ttk.Frame(panel)
        f_alt.pack(anchor=tk.W, fill=tk.X, pady=(4, 0))
        ttk.Label(f_alt, text="Altitude:").pack(side=tk.LEFT)
        self.alt_var = tk.IntVar(value=0)
        ttk.Spinbox(f_alt, from_=0, to=255, textvariable=self.alt_var, width=4).pack(side=tk.LEFT)
        self.alt_hex = ttk.Label(f_alt, text="$00")
        self.alt_hex.pack(side=tk.LEFT, padx=4)
        self.alt_var.trace_add('write', lambda *_: self.alt_hex.configure(
            text=f"${self.alt_var.get() & 0xFF:02X}"))

        # Auto-set depth/alt from type
        def _on_type_change(*_):
            t = self.type_var.get()
            if t in SCENERY_TYPES:
                info = SCENERY_TYPES[t]
                self.depth_var.set(info['depth'])
                self.alt_var.set(info['alt'])
        self.type_var.trace_add('write', _on_type_change)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Enemy wave path reference
        ttk.Label(panel, text="Wave path (enemies):", font=('Helvetica', 10)).pack(anchor=tk.W)
        self.path_var = tk.StringVar(value='Path_ArcadeShips')
        ttk.Entry(panel, textvariable=self.path_var, width=20).pack(anchor=tk.W, fill=tk.X)

        # Enemy count per wave
        f_cnt = ttk.Frame(panel)
        f_cnt.pack(anchor=tk.W, fill=tk.X, pady=(4, 0))
        ttk.Label(f_cnt, text="Count:").pack(side=tk.LEFT)
        self.count_var = tk.IntVar(value=4)
        ttk.Spinbox(f_cnt, from_=1, to=4, textvariable=self.count_var, width=3).pack(side=tk.LEFT)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Timeline length
        f_len = ttk.Frame(panel)
        f_len.pack(anchor=tk.W, fill=tk.X)
        ttk.Label(f_len, text="Timeline (frames):").pack(side=tk.LEFT)
        self.len_var = tk.IntVar(value=TIMELINE_FRAMES)
        ttk.Spinbox(f_len, from_=100, to=3000, textvariable=self.len_var,
                     width=6, increment=100).pack(side=tk.LEFT)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Buttons
        ttk.Button(panel, text="Export Assembly", command=self._export).pack(fill=tk.X, pady=2)
        ttk.Button(panel, text="Save Level", command=self._save).pack(fill=tk.X, pady=2)
        ttk.Button(panel, text="Load Level", command=self._load).pack(fill=tk.X, pady=2)
        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=4)
        ttk.Button(panel, text="Clear all", command=self._clear_all).pack(fill=tk.X, pady=2)

        # Info
        self.info_var = tk.StringVar(value=f"{len(self.objects)} objects placed")
        ttk.Label(panel, textvariable=self.info_var, wraplength=220,
                  foreground='gray').pack(anchor=tk.W, pady=(10, 0))

    # ------------------------------------------------- Coordinate conversion
    def _frame_to_x(self, frame):
        visible = min(200, self.len_var.get())
        off = self.scroll_var.get()
        return MARGIN + (frame - off) / visible * (CANVAS_W - 2 * MARGIN)

    def _x_to_frame(self, x):
        visible = min(200, self.len_var.get())
        off = self.scroll_var.get()
        frame = off + (x - MARGIN) / (CANVAS_W - 2 * MARGIN) * visible
        return max(0, round(frame))

    def _hori_to_y(self, hori):
        return MARGIN + (HORI_MAX - hori) / (HORI_MAX - HORI_MIN) * (CANVAS_H - 2 * MARGIN)

    def _y_to_hori(self, y):
        hori = HORI_MAX - (y - MARGIN) / (CANVAS_H - 2 * MARGIN) * (HORI_MAX - HORI_MIN)
        # Snap to 8
        hori = round(hori / 8) * 8
        return max(HORI_MIN, min(HORI_MAX, hori))

    # ------------------------------------------------- Drawing
    def _draw(self):
        c = self.canvas
        c.delete('all')
        off = self.scroll_var.get()
        visible = min(200, self.len_var.get())

        # Grid — time markers
        for f in range(0, self.len_var.get() + 1, 15):
            if f < off or f > off + visible:
                continue
            x = self._frame_to_x(f)
            color = '#333366' if f % 60 != 0 else '#555599'
            c.create_line(x, MARGIN, x, CANVAS_H - MARGIN, fill=color)
            secs = f / FRAMES_PER_SEC
            c.create_text(x, MARGIN - 10, text=f"{secs:.0f}s",
                          fill='#8888aa', font=('Courier', 11))

        # Grid — horizontal position
        for h in range(HORI_MIN, HORI_MAX + 1, 16):
            y = self._hori_to_y(h)
            color = '#333366' if h != 0 else '#555599'
            dash = (4, 4) if h == 0 else ()
            c.create_line(MARGIN, y, CANVAS_W - MARGIN, y, fill=color, dash=dash)
            if h % 32 == 0:
                c.create_text(MARGIN - 10, y, text=str(h), anchor=tk.E,
                              fill='#8888aa', font=('Courier', 11))

        # Axis labels
        c.create_text(CANVAS_W // 2, 15,
                      text="Time (seconds) -->",
                      fill='#8888aa', font=('Courier', 13))
        c.create_text(20, CANVAS_H // 2, text="Hori", angle=90,
                      fill='#8888aa', font=('Courier', 13))

        # Objects
        for i, obj in enumerate(self.objects):
            f = obj['frame']
            if f < off or f > off + visible:
                continue

            x = self._frame_to_x(f)
            y = self._hori_to_y(obj['hori'])
            info = ALL_TYPES.get(obj['type'], {})
            color = info.get('color', '#ffffff')
            char = info.get('char', '?')

            r = 12 if i == self.selected else 9
            outline = 'white' if i == self.selected else color

            c.create_oval(x - r, y - r, x + r, y + r,
                          fill=color, outline=outline, width=2)
            c.create_text(x, y, text=char, fill='white',
                          font=('Courier', 11, 'bold'))

            if i == self.selected:
                c.create_text(x, y - r - 10,
                              text=f"{obj['type']} f={obj['frame']} h={obj['hori']} d={obj['depth']}",
                              fill=color, font=('Courier', 11))

        # Legend
        lx = CANVAS_W - MARGIN - 10
        ly = MARGIN + 10
        for name, info in ALL_TYPES.items():
            c.create_oval(lx - 6, ly - 6, lx + 6, ly + 6, fill=info['color'])
            c.create_text(lx - 14, ly, text=f"{info['char']} {name}", anchor=tk.E,
                          fill=info['color'], font=('Courier', 11))
            ly += 20

        self.info_var.set(f"{len(self.objects)} objects placed")

    # ------------------------------------------------- Interaction
    def _find_obj(self, cx, cy, threshold=16):
        for i, obj in enumerate(self.objects):
            x = self._frame_to_x(obj['frame'])
            y = self._hori_to_y(obj['hori'])
            if abs(cx - x) < threshold and abs(cy - y) < threshold:
                return i
        return None

    def _on_click(self, event):
        idx = self._find_obj(event.x, event.y)
        if idx is not None:
            self.selected = idx
            self.dragging = True
            self._draw()
            return

        # Place new object
        frame = self._x_to_frame(event.x)
        hori = self._y_to_hori(event.y)
        obj_type = self.type_var.get()
        self.objects.append({
            'type': obj_type,
            'frame': frame,
            'hori': hori,
            'depth': self.depth_var.get(),
            'alt': self.alt_var.get(),
        })
        self.selected = len(self.objects) - 1
        self._draw()

    def _on_drag(self, event):
        if self.dragging and self.selected is not None:
            obj = self.objects[self.selected]
            obj['frame'] = self._x_to_frame(event.x)
            obj['hori'] = self._y_to_hori(event.y)
            self._draw()

    def _on_release(self, event):
        self.dragging = False

    def _on_right_click(self, event):
        idx = self._find_obj(event.x, event.y)
        if idx is not None:
            self.objects.pop(idx)
            self.selected = None
            self._draw()

    def _on_delete(self, event):
        if self.selected is not None and self.selected < len(self.objects):
            self.objects.pop(self.selected)
            self.selected = None
            self._draw()

    def _clear_all(self):
        self.objects = []
        self.selected = None
        self._draw()

    # ------------------------------------------------- Save / Load
    def _save(self):
        path = filedialog.asksaveasfilename(
            defaultextension=".json",
            filetypes=[("JSON", "*.json"), ("All", "*.*")],
            initialfile="level.json"
        )
        if path:
            with open(path, 'w') as f:
                json.dump({'objects': self.objects}, f, indent=2)
            self.info_var.set(f"Saved {len(self.objects)} objects to {os.path.basename(path)}")

    def _load(self):
        path = filedialog.askopenfilename(
            filetypes=[("JSON", "*.json"), ("All", "*.*")]
        )
        if path:
            with open(path) as f:
                data = json.load(f)
            self.objects = data.get('objects', [])
            self.selected = None
            self._draw()
            self.info_var.set(f"Loaded {len(self.objects)} objects from {os.path.basename(path)}")

    # ------------------------------------------------- Export
    def _export(self):
        if not self.objects:
            self.info_var.set("No objects to export.")
            return

        # Sort by frame
        sorted_objs = sorted(self.objects, key=lambda o: o['frame'])

        lines = []
        lines.append(f"; Level script generated by level_editor.py")
        lines.append(f"; {len(sorted_objs)} events over {sorted_objs[-1]['frame']} frames")
        lines.append(f"")

        # Group into scenery and enemy waves
        scenery = [o for o in sorted_objs if o['type'] in SCENERY_TYPES]
        enemies = [o for o in sorted_objs if o['type'] in ENEMY_TYPES]

        # Scenery spawn table: frame, nature, hori_offset, depth, altitude
        if scenery:
            lines.append(f"; ---- Scenery spawn table ({len(scenery)} objects) ----")
            lines.append(f"; Format: frame (word), nature (byte), hori_offset (signed byte), altitude (byte)")
            lines.append(f"SceneryScript")
            lines.append(f"            da     {len(scenery)}        ; count")
            for obj in scenery:
                info = SCENERY_TYPES[obj['type']]
                hori = obj['hori'] & 0xFFFF
                hori_b = obj['hori'] & 0xFF
                lines.append(
                    f"            da     {obj['frame']}              ; frame")
                lines.append(
                    f"            dfb    {info['nature']},${hori_b:02X},${obj['alt'] & 0xFF:02X}"
                    f"        ; {obj['type']} hori={obj['hori']} alt=${obj['alt']:02X}")
            lines.append(f"")

        # Enemy wave events: frame, nature, count, path label
        if enemies:
            # Group enemies by frame (within 5 frames = same wave)
            waves = []
            current_wave = [enemies[0]]
            for e in enemies[1:]:
                if e['frame'] - current_wave[0]['frame'] <= 5 and e['type'] == current_wave[0]['type']:
                    current_wave.append(e)
                else:
                    waves.append(current_wave)
                    current_wave = [e]
            waves.append(current_wave)

            lines.append(f"; ---- Enemy wave table ({len(waves)} waves) ----")
            lines.append(f"; Format: frame (word), nature (byte), count (byte), path label")
            lines.append(f"EnemyScript")
            lines.append(f"            da     {len(waves)}           ; wave count")
            for wave in waves:
                e = wave[0]
                info = ENEMY_TYPES[e['type']]
                count = len(wave)
                path = self.path_var.get()
                lines.append(
                    f"            da     {e['frame']}              ; frame")
                lines.append(
                    f"            dfb    {info['nature']}           ; {info['nature_name']}")
                lines.append(
                    f"            dfb    {count}                    ; {count} enemies")
                lines.append(
                    f"            da     {path}          ; path table")
                # Per-enemy horizontal offsets
                horis = [o['hori'] for o in wave]
                hori_str = ','.join(f"${h & 0xFF:02X}" for h in horis)
                lines.append(
                    f"            dfb    {hori_str}   ; hori offsets")
                lines.append(f"")

        text = "\n".join(lines)

        # Show in window
        win = tk.Toplevel(self.root)
        win.title("Exported Assembly — Level Script")
        win.geometry("800x600")
        txt = tk.Text(win, font=('Courier', 14), bg='#1e1e1e', fg='#d4d4d4',
                      insertbackground='white')
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert('1.0', text)

        self.root.clipboard_clear()
        self.root.clipboard_append(text)

        save_path = filedialog.asksaveasfilename(
            defaultextension=".s",
            filetypes=[("Assembly", "*.s"), ("Text", "*.txt"), ("All", "*.*")],
            initialfile="level_script.s",
            initialdir="."
        )
        if save_path:
            with open(save_path, 'w') as f:
                f.write(text)
            self.info_var.set(f"Saved to {save_path} (also on clipboard)")
        else:
            self.info_var.set("Copied to clipboard.")


def main():
    root = tk.Tk()
    root.geometry("1500x600")
    LevelEditor(root)
    root.mainloop()


if __name__ == '__main__':
    main()
