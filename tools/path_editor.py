#!/usr/bin/env python3
"""Visual path editor for Space Harrier GS enemy movement patterns.

Usage: python3 tools/path_editor.py

Top-down view: X = horizontal world position, Y = depth (far at top, near at bottom).
Click to add waypoints, drag to move them, right-click to delete.
The tool interpolates between waypoints and exports Merlin32 assembly.
"""

import tkinter as tk
from tkinter import ttk, filedialog
import math

# Game constants
DECALAGE_Y = [40, 32, 26, 22, 18, 15, 13, 11, 9, 7, 6, 5, 4, 3, 2, 1]
MAX_DEPTH = 14

# Canvas — top-down view
CANVAS_W = 1100
CANVAS_H = 560
MARGIN = 60

# Canvas — altitude view
ALT_CANVAS_H = 400
ALT_MAX = 0xFF  # max altitude value

# World coordinate range for horizontal axis
WORLD_H_MIN = -200
WORLD_H_MAX = 200

ENEMY_COLORS = ['#ff4444', '#44cc44', '#4488ff', '#ffcc00']
ENEMY_NAMES = ['Enemy 1 (red)', 'Enemy 2 (green)', 'Enemy 3 (blue)', 'Enemy 4 (yellow)']

# Enemy types with their nature codes and ShapeInfo defaults
ENEMY_TYPES = {
    'Ship':    {'nature': '$83', 'nature_name': 'SHIP_NATURE',    'base': 92,  'depths': 15, 'anim': 0, 'speed': 0},
    'Robot':   {'nature': '$84', 'nature_name': 'ROBOT_NATURE',   'base': 116, 'depths': 15, 'anim': 0, 'speed': 0},
    'Trident': {'nature': '$85', 'nature_name': 'TRIDENT_NATURE', 'base': 107, 'depths': 9,  'anim': 3, 'speed': 2},
}
ENEMY_TYPE_NAMES = list(ENEMY_TYPES.keys())


class PathEditor:
    def __init__(self, root):
        self.root = root
        root.title("Space Harrier GS — Path Editor")

        # State: 4 enemies, each with a list of waypoints
        # Each waypoint: {'hori': float, 'depth': int, 'alt': int}
        self.paths = {i: [] for i in range(4)}
        self.current_enemy = 0
        self.selected_wp = None
        self.dragging = False
        self.animating = False

        self._alt_dragging = None

        self._build_ui()
        self._draw_grid()
        self._draw_alt()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        main = ttk.Frame(self.root)
        main.pack(fill=tk.BOTH, expand=True, padx=5, pady=5)

        # Left frame for both canvases
        left = ttk.Frame(main)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        # Top-down canvas
        self.canvas = tk.Canvas(left, width=CANVAS_W, height=CANVAS_H,
                                bg='#111122', highlightthickness=0)
        self.canvas.pack(fill=tk.BOTH, expand=True)
        self.canvas.bind('<Button-1>', self._on_click)
        self.canvas.bind('<B1-Motion>', self._on_drag)
        self.canvas.bind('<ButtonRelease-1>', self._on_release)
        self.canvas.bind('<Button-2>', self._on_right_click)   # macOS

        # Altitude canvas (side view: waypoint index vs altitude)
        self.alt_canvas = tk.Canvas(left, width=CANVAS_W, height=ALT_CANVAS_H,
                                    bg='#0e0e1a', highlightthickness=0)
        self.alt_canvas.pack(fill=tk.X)
        self.alt_canvas.bind('<Button-1>', self._alt_on_click)
        self.alt_canvas.bind('<B1-Motion>', self._alt_on_drag)
        self.alt_canvas.bind('<ButtonRelease-1>', self._alt_on_release)
        self.canvas.bind('<Button-3>', self._on_right_click)   # Linux/Win
        self.root.bind('<BackSpace>', self._on_delete_last)
        self.root.bind('<Delete>', self._on_delete_last)

        # ---- Right panel ----
        panel = ttk.Frame(main, width=220)
        panel.pack(side=tk.RIGHT, fill=tk.Y, padx=(8, 0))

        # Enemy selector
        ttk.Label(panel, text="Active enemy:", font=('Helvetica', 11, 'bold')).pack(anchor=tk.W)
        self.enemy_var = tk.IntVar(value=0)
        for i in range(4):
            ttk.Radiobutton(panel, text=ENEMY_NAMES[i],
                            variable=self.enemy_var, value=i,
                            command=self._on_enemy_change).pack(anchor=tk.W)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Enemy type
        ttk.Label(panel, text="Enemy type:").pack(anchor=tk.W)
        self.etype_var = tk.StringVar(value='Ship')
        ttk.OptionMenu(panel, self.etype_var, 'Ship', *ENEMY_TYPE_NAMES).pack(anchor=tk.W, fill=tk.X)

        # Animation
        f_anim = ttk.Frame(panel)
        f_anim.pack(anchor=tk.W, fill=tk.X, pady=(4, 0))
        ttk.Label(f_anim, text="Anim frames:").pack(side=tk.LEFT)
        self.anim_var = tk.IntVar(value=0)
        ttk.Spinbox(f_anim, from_=0, to=8, textvariable=self.anim_var, width=3).pack(side=tk.LEFT)

        f_aspd = ttk.Frame(panel)
        f_aspd.pack(anchor=tk.W, fill=tk.X)
        ttk.Label(f_aspd, text="Anim speed:").pack(side=tk.LEFT)
        self.aspeed_var = tk.IntVar(value=0)
        ttk.Spinbox(f_aspd, from_=0, to=5, textvariable=self.aspeed_var, width=3).pack(side=tk.LEFT)
        ttk.Label(f_aspd, text="(shift)").pack(side=tk.LEFT)

        # Auto-fill from enemy type
        def _on_etype(*_):
            t = ENEMY_TYPES.get(self.etype_var.get(), {})
            self.anim_var.set(t.get('anim', 0))
            self.aspeed_var.set(t.get('speed', 0))
        self.etype_var.trace_add('write', _on_etype)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Frames per segment
        ttk.Label(panel, text="Frames between waypoints:").pack(anchor=tk.W)
        self.fps_var = tk.IntVar(value=5)
        ttk.Spinbox(panel, from_=1, to=30, textvariable=self.fps_var,
                     width=5, command=self._on_param_change).pack(anchor=tk.W)

        # Altitude
        ttk.Label(panel, text="Altitude (new waypoints):").pack(anchor=tk.W, pady=(8, 0))
        self.alt_var = tk.IntVar(value=80)
        self._alt_scale = ttk.Scale(panel, from_=0, to=128, variable=self.alt_var,
                  orient=tk.HORIZONTAL).pack(fill=tk.X)
        self.alt_label = ttk.Label(panel, text="$50")
        self.alt_label.pack(anchor=tk.W)
        def _snap_alt(*_):
            v = self.alt_var.get()
            snapped = round(v / 8) * 8
            if snapped != v:
                self.alt_var.set(snapped)
            self.alt_label.configure(text=f"${snapped & 0xFF:02X}")
        self.alt_var.trace_add('write', _snap_alt)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Stagger
        ttk.Label(panel, text="Stagger delay (frames):").pack(anchor=tk.W)
        self.stagger_vars = []
        for i in range(4):
            f = ttk.Frame(panel)
            f.pack(anchor=tk.W)
            ttk.Label(f, text=f"E{i+1}:").pack(side=tk.LEFT)
            sv = tk.IntVar(value=i * 3)
            self.stagger_vars.append(sv)
            ttk.Spinbox(f, from_=0, to=60, textvariable=sv, width=4).pack(side=tk.LEFT)

        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=8)

        # Buttons
        ttk.Button(panel, text="▶  Preview", command=self._preview).pack(fill=tk.X, pady=2)
        ttk.Button(panel, text="⏹  Stop", command=self._stop_preview).pack(fill=tk.X, pady=2)
        ttk.Button(panel, text="Export Assembly", command=self._export).pack(fill=tk.X, pady=2)
        ttk.Separator(panel, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=4)
        ttk.Button(panel, text="Clear current enemy", command=self._clear_current).pack(fill=tk.X, pady=2)
        ttk.Button(panel, text="Clear all", command=self._clear_all).pack(fill=tk.X, pady=2)

        # Info bar
        self.info_var = tk.StringVar(value="Click canvas to add waypoints.")
        ttk.Label(panel, textvariable=self.info_var, wraplength=200,
                  foreground='gray').pack(anchor=tk.W, pady=(10, 0))

    # --------------------------------------------------------- Coordinate conversion
    def _world_to_canvas(self, hori, depth):
        cx = MARGIN + (hori - WORLD_H_MIN) / (WORLD_H_MAX - WORLD_H_MIN) * (CANVAS_W - 2 * MARGIN)
        cy = MARGIN + (MAX_DEPTH - depth) / MAX_DEPTH * (CANVAS_H - 2 * MARGIN)
        return cx, cy

    def _canvas_to_world(self, cx, cy):
        hori = WORLD_H_MIN + (cx - MARGIN) / (CANVAS_W - 2 * MARGIN) * (WORLD_H_MAX - WORLD_H_MIN)
        depth = MAX_DEPTH - (cy - MARGIN) / (CANVAS_H - 2 * MARGIN) * MAX_DEPTH
        depth = max(0, min(MAX_DEPTH, round(depth)))
        # Snap horizontal to grid of 8 (matching dHori granularity)
        hori = max(WORLD_H_MIN, min(WORLD_H_MAX, round(hori / 8) * 8))
        return hori, depth

    # --------------------------------------------------------- Drawing
    def _draw_grid(self):
        self.canvas.delete('grid')
        c = self.canvas

        # Vertical grid lines (every 32 world units, matching snap of 8)
        for h in range(WORLD_H_MIN, WORLD_H_MAX + 1, 32):
            x, y1 = self._world_to_canvas(h, 0)
            _, y2 = self._world_to_canvas(h, MAX_DEPTH)
            if h == 0:
                c.create_line(x, y1, x, y2, fill='#444477', dash=(4, 4), tags='grid')
                c.create_text(x, y2 - 8, text="camera", fill='#666699',
                              font=('Courier', 13), tags='grid')
            else:
                c.create_line(x, y1, x, y2, fill='#1a1a33', tags='grid')

        # Depth grid lines
        for d in range(MAX_DEPTH + 1):
            x1, y = self._world_to_canvas(WORLD_H_MIN, d)
            x2, _ = self._world_to_canvas(WORLD_H_MAX, d)
            color = '#333366' if d % 5 != 0 else '#555599'
            c.create_line(x1, y, x2, y, fill=color, tags='grid')
            c.create_text(MARGIN - 8, y, text=str(d), anchor=tk.E,
                          fill='#8888aa', font=('Courier', 13), tags='grid')

        # Screen-edge indicators at each depth
        for d in range(MAX_DEPTH + 1):
            dec = DECALAGE_Y[d] if d < len(DECALAGE_Y) else 1
            # Screen col 0 and $7F: world offset = col * 16 / dec - $40 * 16 / dec
            if dec > 0:
                edge_world = 64 * 16 / dec   # half-screen in world units
                lx, ly = self._world_to_canvas(-edge_world, d)
                rx, _ = self._world_to_canvas(edge_world, d)
                c.create_line(lx, ly, lx, ly + 4, fill='#666699', tags='grid')
                c.create_line(rx, ly, rx, ly + 4, fill='#666699', tags='grid')

        # Axis labels
        c.create_text(CANVAS_W // 2, 15, text="← Left          Horizontal          Right →",
                      fill='#8888aa', font=('Courier', 13), tags='grid')
        c.create_text(15, CANVAS_H // 2, text="Depth", angle=90,
                      fill='#8888aa', font=('Courier', 13), tags='grid')
        c.create_text(CANVAS_W // 2, MARGIN - 20, text="Far (horizon)",
                      fill='#666688', font=('Courier', 13), tags='grid')
        c.create_text(CANVAS_W // 2, CANVAS_H - MARGIN + 20, text="Near (player)",
                      fill='#666688', font=('Courier', 13), tags='grid')

    def _draw_paths(self):
        self.canvas.delete('path')

        for ei in range(4):
            wps = self.paths[ei]
            if not wps:
                continue

            color = ENEMY_COLORS[ei]
            width = 3 if ei == self.current_enemy else 1
            alpha_tag = 'path'

            # Interpolated line
            if len(wps) > 1:
                frames = self._interpolate(wps, self.fps_var.get())
                pts = []
                for f in frames:
                    cx, cy = self._world_to_canvas(f['hori'], f['depth'])
                    pts.extend([cx, cy])
                if len(pts) >= 4:
                    self.canvas.create_line(pts, fill=color, width=width,
                                           tags=alpha_tag)

            # Waypoint dots — size scales with altitude
            for i, wp in enumerate(wps):
                cx, cy = self._world_to_canvas(wp['hori'], wp['depth'])
                alt_scale = 4 + wp['alt'] / 12  # higher alt = bigger dot
                r = int(alt_scale) if ei == self.current_enemy else max(3, int(alt_scale * 0.6))
                outline = 'white' if ei == self.current_enemy else color
                self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r,
                                        fill=color, outline=outline, width=2,
                                        tags=alpha_tag)
                if ei == self.current_enemy:
                    self.canvas.create_text(cx, cy - r - 8,
                                            text=f"{i} (d{wp['depth']} a${wp['alt']:02X})",
                                            fill=color, font=('Courier', 13),
                                            tags=alpha_tag)

    # ------------------------------------------------- Altitude view
    def _alt_wp_x(self, idx, total):
        """X position of waypoint idx in altitude canvas."""
        if total <= 1:
            return MARGIN + (CANVAS_W - 2 * MARGIN) // 2
        return MARGIN + idx / (total - 1) * (CANVAS_W - 2 * MARGIN)

    def _alt_y(self, alt):
        """Y position for altitude value."""
        m = 20  # top/bottom margin in alt canvas
        return m + (1 - alt / ALT_MAX) * (ALT_CANVAS_H - 2 * m)

    def _alt_y_to_val(self, y):
        m = 20
        val = (1 - (y - m) / (ALT_CANVAS_H - 2 * m)) * ALT_MAX
        # Snap to grid of $08
        val = round(val / 8) * 8
        return max(0, min(ALT_MAX, int(val)))

    def _draw_alt(self):
        c = self.alt_canvas
        c.delete('all')
        m = 20

        # Background grid lines for altitude — fine ($08) and coarse ($20)
        for a in range(0, ALT_MAX + 1, 0x08):
            y = self._alt_y(a)
            if a % 0x20 == 0:
                c.create_line(MARGIN, y, CANVAS_W - MARGIN, y,
                              fill='#222244', tags='altgrid')
                c.create_text(MARGIN - 8, y, text=f"${a:02X}", anchor=tk.E,
                              fill='#6666aa', font=('Courier', 13), tags='altgrid')
            else:
                c.create_line(MARGIN, y, CANVAS_W - MARGIN, y,
                              fill='#181830', tags='altgrid')

        # Ground line (alt=0)
        y0 = self._alt_y(0)
        c.create_line(MARGIN, y0, CANVAS_W - MARGIN, y0,
                      fill='#445544', dash=(3, 3), tags='altgrid')
        c.create_text(MARGIN - 8, y0, text="gnd", anchor=tk.E,
                      fill='#668866', font=('Courier', 13), tags='altgrid')

        # Label
        c.create_text(CANVAS_W // 2, 10, text="Altitude (drag waypoints up/down)",
                      fill='#8888aa', font=('Courier', 13))

        # Draw all enemies
        for ei in range(4):
            wps = self.paths[ei]
            if not wps:
                continue
            color = ENEMY_COLORS[ei]
            n = len(wps)
            width = 2 if ei == self.current_enemy else 1

            # Lines between waypoints
            if n > 1:
                pts = []
                for i, wp in enumerate(wps):
                    x = self._alt_wp_x(i, n)
                    y = self._alt_y(wp['alt'])
                    pts.extend([x, y])
                c.create_line(pts, fill=color, width=width)

            # Dots
            for i, wp in enumerate(wps):
                x = self._alt_wp_x(i, n)
                y = self._alt_y(wp['alt'])
                r = 7 if ei == self.current_enemy else 4
                outline = 'white' if ei == self.current_enemy else color
                c.create_oval(x - r, y - r, x + r, y + r,
                              fill=color, outline=outline, width=2)
                if ei == self.current_enemy:
                    c.create_text(x, y - 12,
                                  text=f"{i}: ${wp['alt']:02X}",
                                  fill=color, font=('Courier', 13))

    def _alt_find_wp(self, cx, cy, threshold=14):
        wps = self.paths[self.current_enemy]
        n = len(wps)
        for i, wp in enumerate(wps):
            x = self._alt_wp_x(i, n)
            y = self._alt_y(wp['alt'])
            if abs(cx - x) < threshold and abs(cy - y) < threshold:
                return i
        return None

    def _alt_on_click(self, event):
        idx = self._alt_find_wp(event.x, event.y)
        if idx is not None:
            self._alt_dragging = idx
        else:
            self._alt_dragging = None

    def _alt_on_drag(self, event):
        if hasattr(self, '_alt_dragging') and self._alt_dragging is not None:
            wp = self.paths[self.current_enemy][self._alt_dragging]
            wp['alt'] = self._alt_y_to_val(event.y)
            self._draw_paths()
            self._draw_alt()
            self._update_info()

    def _alt_on_release(self, event):
        self._alt_dragging = None

    # --------------------------------------------------------- Interaction
    def _find_wp(self, cx, cy, threshold=14):
        for i, wp in enumerate(self.paths[self.current_enemy]):
            wx, wy = self._world_to_canvas(wp['hori'], wp['depth'])
            if abs(cx - wx) < threshold and abs(cy - wy) < threshold:
                return i
        return None

    def _on_click(self, event):
        idx = self._find_wp(event.x, event.y)
        if idx is not None:
            self.selected_wp = idx
            self.dragging = True
            return

        hori, depth = self._canvas_to_world(event.x, event.y)
        self.paths[self.current_enemy].append({
            'hori': round(hori), 'depth': depth, 'alt': self.alt_var.get()
        })
        self._draw_paths()
        self._draw_alt()
        self._update_info()

    def _on_drag(self, event):
        if self.dragging and self.selected_wp is not None:
            hori, depth = self._canvas_to_world(event.x, event.y)
            wp = self.paths[self.current_enemy][self.selected_wp]
            wp['hori'] = round(hori)
            wp['depth'] = depth
            self._draw_paths()
            self._draw_alt()
            self._update_info()

    def _on_release(self, event):
        self.dragging = False
        self.selected_wp = None

    def _on_right_click(self, event):
        idx = self._find_wp(event.x, event.y)
        if idx is not None:
            self.paths[self.current_enemy].pop(idx)
            self._draw_paths()
            self._draw_alt()
            self._update_info()

    def _on_delete_last(self, event):
        wps = self.paths[self.current_enemy]
        if wps:
            wps.pop()
            self._draw_paths()
            self._draw_alt()
            self._update_info()

    def _on_enemy_change(self):
        self.current_enemy = self.enemy_var.get()
        self._draw_paths()
        self._draw_alt()
        self._update_info()

    def _on_param_change(self):
        self._draw_paths()
        self._draw_alt()
        self._update_info()

    def _update_info(self):
        wps = self.paths[self.current_enemy]
        n = len(wps)
        fps = self.fps_var.get()
        total = max(0, n - 1) * fps + 1 if n >= 2 else 0
        self.info_var.set(
            f"Enemy {self.current_enemy + 1}: {n} waypoints → {total} frames\n"
            f"Click to add, drag to move, right-click/Backspace to delete."
        )

    def _clear_current(self):
        self.paths[self.current_enemy] = []
        self._draw_paths()
        self._draw_alt()
        self._update_info()

    def _clear_all(self):
        self.paths = {i: [] for i in range(4)}
        self._draw_paths()
        self._draw_alt()
        self._update_info()

    # --------------------------------------------------------- Interpolation
    def _interpolate(self, waypoints, frames_per_seg):
        """Linearly interpolate waypoints into per-frame positions."""
        if len(waypoints) < 2:
            return list(waypoints)

        frames = []
        for i in range(len(waypoints) - 1):
            w0 = waypoints[i]
            w1 = waypoints[i + 1]
            for f in range(frames_per_seg):
                t = f / frames_per_seg
                frames.append({
                    'hori': w0['hori'] + (w1['hori'] - w0['hori']) * t,
                    'depth': round(w0['depth'] + (w1['depth'] - w0['depth']) * t),
                    'alt': round(w0['alt'] + (w1['alt'] - w0['alt']) * t),
                })
        # Final waypoint
        frames.append({
            'hori': waypoints[-1]['hori'],
            'depth': waypoints[-1]['depth'],
            'alt': waypoints[-1]['alt'],
        })
        return frames

    def _frames_to_deltas(self, frames):
        """Convert absolute positions to (dHori, dDepth, altitude) per frame."""
        deltas = []
        for i in range(1, len(frames)):
            dh = round(frames[i]['hori'] - frames[i - 1]['hori'])
            dd = frames[i]['depth'] - frames[i - 1]['depth']
            alt = frames[i]['alt']
            dh = max(-128, min(127, dh))
            dd = max(-128, min(127, dd))
            alt = max(0, min(255, alt))
            deltas.append((dh, dd, alt))
        return deltas

    # --------------------------------------------------------- Preview
    def _preview(self):
        if self.animating:
            return
        self.animating = True

        fps = self.fps_var.get()
        all_data = {}
        max_len = 0
        for ei in range(4):
            wps = self.paths[ei]
            if len(wps) < 2:
                continue
            frames = self._interpolate(wps, fps)
            stagger = self.stagger_vars[ei].get()
            all_data[ei] = (frames, stagger)
            max_len = max(max_len, len(frames) + stagger)

        if not all_data:
            self.animating = False
            return

        def step(frame_num):
            if not self.animating:
                self.canvas.delete('anim')
                return
            self.canvas.delete('anim')

            for ei, (frames, stagger) in all_data.items():
                fi = frame_num - stagger
                if fi < 0 or fi >= len(frames):
                    continue
                f = frames[fi]
                cx, cy = self._world_to_canvas(f['hori'], f['depth'])

                # Size based on depth (closer = bigger)
                r = 4 + (MAX_DEPTH - f['depth']) * 0.8
                color = ENEMY_COLORS[ei]
                self.canvas.create_oval(cx - r, cy - r, cx + r, cy + r,
                                        fill=color, outline='white', width=2,
                                        tags='anim')

            if frame_num < max_len + 5:
                self.root.after(80, step, frame_num + 1)
            else:
                self.canvas.delete('anim')
                self.animating = False

        step(0)

    def _stop_preview(self):
        self.animating = False

    # --------------------------------------------------------- Export
    def _export(self):
        fps = self.fps_var.get()
        etype = self.etype_var.get()
        einfo = ENEMY_TYPES.get(etype, ENEMY_TYPES['Ship'])
        num_anim = self.anim_var.get()
        anim_speed = self.aspeed_var.get()

        # Find which enemies have paths
        active = {}
        for ei in range(4):
            if len(self.paths[ei]) >= 2:
                active[ei] = self._interpolate(self.paths[ei], fps)

        if not active:
            self.info_var.set("Need at least 2 waypoints on one enemy to export.")
            return

        # Compute max stagger for padding
        max_stagger = max(self.stagger_vars[ei].get() for ei in active)

        lines = []
        lines.append(f"; Path generated by path_editor.py")
        lines.append(f"; Enemy type: {etype} ({einfo['nature_name']})")
        if num_anim > 0:
            lines.append(f"; Animation: {num_anim} frames, speed {anim_speed}")
        lines.append(f"")

        # Check if all enemies share the same path (stagger-only mode)
        # or have independent paths
        first_ei = min(active.keys())
        all_same = all(
            self.paths[ei] == self.paths[first_ei]
            for ei in active if ei != first_ei
        )

        if all_same or len(active) == 1:
            # Single shared path with stagger
            frames = active[first_ei]
            deltas = self._frames_to_deltas(frames)
            first_wp = self.paths[first_ei][0]
            total = len(deltas) + max_stagger
            pad_alt = first_wp['alt']

            lines.append(f"; {len(deltas)} movement frames + {max_stagger} stagger padding = {total} total")
            lines.append(f"; Start: hori={first_wp['hori']}, depth={first_wp['depth']}, alt=${first_wp['alt']:02X}")
            lines.append(f"")
            lines.append(f"Path_Custom")
            lines.append(f"            dfb    {total}               ; numFrames")

            if max_stagger > 0:
                lines.append(f"            ; -- Stagger padding ({max_stagger} frames) --")
                for i in range(max_stagger):
                    lines.append(f"            dfb    0,0,${pad_alt:02X}          ; pad {i}")

            lines.append(f"            ; -- Movement ({len(deltas)} frames) --")
            for i, (dh, dd, alt) in enumerate(deltas):
                dh_b = dh & 0xFF
                dd_b = dd & 0xFF
                lines.append(
                    f"            dfb    ${dh_b:02X},${dd_b:02X},${alt:02X}"
                    f"      ; fr {i}: dH={dh:+d} dD={dd:+d} alt=${alt:02X}"
                )
        else:
            # Independent paths per enemy
            for ei in sorted(active.keys()):
                frames = active[ei]
                deltas = self._frames_to_deltas(frames)
                first_wp = self.paths[ei][0]
                total = len(deltas)

                lines.append(f"Path_E{ei}")
                lines.append(f"            dfb    {total}               ; numFrames")
                lines.append(f"            ; Start: hori={first_wp['hori']}, depth={first_wp['depth']}, alt=${first_wp['alt']:02X}")
                for i, (dh, dd, alt) in enumerate(deltas):
                    dh_b = dh & 0xFF
                    dd_b = dd & 0xFF
                    lines.append(
                        f"            dfb    ${dh_b:02X},${dd_b:02X},${alt:02X}"
                        f"      ; fr {i}: dH={dh:+d} dD={dd:+d} alt=${alt:02X}"
                    )
                lines.append(f"")

        # Stagger table
        lines.append(f"")
        lines.append(f"; Stagger table (word, indexed by Y=0,2,4,6)")
        lines.append(f"PathStagger_Custom")
        for ei in range(4):
            sv = self.stagger_vars[ei].get()
            start = max_stagger - sv
            lines.append(f"            da     {start}               ; enemy {ei}: start at frame {start}")

        # ShapeInfo entry
        lines.append(f"")
        lines.append(f"; ShapeInfo entry for {etype}:")
        lines.append(f";            da     {einfo['base']},{num_anim}*256+{einfo['depths']},{anim_speed}"
                      f"     ; {etype}: base {einfo['base']}, {einfo['depths']} depths, {num_anim} anim, speed {anim_speed}")

        # Spawn snippet
        first_wp = self.paths[first_ei][0]
        hori_offset = round(first_wp['hori'])
        lines.append(f"")
        lines.append(f"; Spawn snippet:")
        lines.append(f";   nature = {einfo['nature_name']} ({einfo['nature']})")
        lines.append(f";   depth = {first_wp['depth']}")
        lines.append(f";   altitude = ${first_wp['alt']:02X}")
        if hori_offset >= 0:
            lines.append(f";   hori = Coordonnee_X + ${abs(hori_offset):02X}")
        else:
            lines.append(f";   hori = Coordonnee_X - ${abs(hori_offset):02X}")

        text = "\n".join(lines)

        # Show in window
        win = tk.Toplevel(self.root)
        win.title("Exported Assembly — Path Data")
        win.geometry("700x550")
        txt = tk.Text(win, font=('Courier', 14), bg='#1e1e1e', fg='#d4d4d4',
                      insertbackground='white')
        txt.pack(fill=tk.BOTH, expand=True)
        txt.insert('1.0', text)

        # Copy to clipboard
        self.root.clipboard_clear()
        self.root.clipboard_append(text)

        # Offer save
        save_path = filedialog.asksaveasfilename(
            defaultextension=".s",
            filetypes=[("Assembly", "*.s"), ("Text", "*.txt"), ("All", "*.*")],
            initialfile="path_data.s",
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
    root.geometry("1400x1030")
    PathEditor(root)
    root.mainloop()


if __name__ == '__main__':
    main()
