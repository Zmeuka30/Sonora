"""New Year decorations for Sonora: falling snow and a spinning snowflake."""
from __future__ import annotations

import math
import random
import sys
import time
import tkinter as tk
from typing import Any

from .theme import luminance, mix

_KEY_COLOR = "#010203"
_FLAKE_GLYPHS = ("❄", "❅", "❆")

# Снег: целевой интервал кадра ~24 мс (около 42 кадров в секунду).
# Планировщик компенсирует время, потраченное на отрисовку, чтобы движение
# оставалось равномерным даже при небольшой нагрузке.
_FRAME_MS = 24
_MAX_DT = 0.05


# --------------------------------------------------------------------------- #
#  Снежинка для сайдбара (лёгкий canvas, плавно вращается)
# --------------------------------------------------------------------------- #

class SnowflakeIcon(tk.Canvas):
    """Маленькая вращающаяся снежинка. Рисуется тремя линиями — почти без нагрузки."""

    def __init__(self, parent: tk.Misc, bg: str, color: str, size: int = 20) -> None:
        super().__init__(parent, width=size, height=size, bg=bg, highlightthickness=0, bd=0, relief="flat")
        self._size = float(size)
        self._color = color
        self._angle = 0.0
        self._job: str | None = None
        self._animated = True
        self._last = time.perf_counter()
        self._lines: list[int] = []
        # три диаметра = шесть лучей
        for _ in range(3):
            self._lines.append(self.create_line(0, 0, 0, 0, fill=color, width=2, capstyle="round"))
        self._center = self.create_oval(0, 0, 0, 0, fill=color, outline="")
        cx = cy = self._size / 2.0
        rr = self._size * 0.085
        self.coords(self._center, cx - rr, cy - rr, cx + rr, cy + rr)
        self._draw()
        self._schedule()

    def _draw(self) -> None:
        cx = cy = self._size / 2.0
        r = self._size * 0.34
        for i, item in enumerate(self._lines):
            a = self._angle + i * math.pi / 3.0
            dx = math.cos(a) * r
            dy = math.sin(a) * r
            self.coords(item, cx - dx, cy - dy, cx + dx, cy + dy)

    def set_animated(self, enabled: bool) -> None:
        enabled = bool(enabled)
        if enabled == self._animated:
            return
        self._animated = enabled
        self._last = time.perf_counter()
        if enabled:
            self._schedule()
        else:
            self._cancel()

    def _cancel(self) -> None:
        job = self._job
        self._job = None
        if job is not None:
            try:
                self.after_cancel(job)
            except Exception:
                pass

    def _schedule(self) -> None:
        if not self._animated or self._job is not None:
            return
        try:
            self._job = self.after(40, self._tick)
        except Exception:
            self._job = None

    def _tick(self) -> None:
        self._job = None
        t0 = time.perf_counter()
        try:
            if not self.winfo_exists() or not self._animated:
                return
            dt = min(0.06, max(0.001, t0 - self._last))
            self._last = t0
            self._angle = (self._angle + dt * 0.85) % math.tau
            self._draw()
            elapsed = time.perf_counter() - t0
            self._job = self.after(max(8, int(40 - elapsed * 1000.0)), self._tick)
        except Exception:
            self._job = None

    def stop(self) -> None:
        self._animated = False
        self._cancel()


# --------------------------------------------------------------------------- #
#  Падающий снег поверх окна (прозрачный слой, клики проходят сквозь)
# --------------------------------------------------------------------------- #

class SnowOverlay:
    """Отдельное прозрачное окно-слой: снежинки и снег поверх приложения."""

    def __init__(self, app: Any) -> None:
        self.app = app
        self.animated = bool(getattr(app, "animations", True))
        self._win: tk.Toplevel | None = None
        self._canvas: tk.Canvas | None = None
        self._job: str | None = None
        self._flakes: list[dict[str, Any]] = []
        self._rng = random.Random()
        self._w = 0
        self._h = 0
        self._time = 0.0
        self._last = time.perf_counter()
        self._geom: tuple[int, int, int, int] | None = None
        self._visible = False
        self._dot_colors: list[str] = ["#FFFFFF", "#DCE9FF"]
        self._flake_colors: list[str] = ["#FFFFFF", "#CFE3FF"]
        self._hwnd: int | None = None
        self._ticks = 0
        self._create()

    # ------------------------------------------------------------- создание
    def _create(self) -> None:
        try:
            win = tk.Toplevel(self.app)
            win.overrideredirect(True)
            try:
                win.attributes("-transparentcolor", _KEY_COLOR)
            except Exception:
                pass
            try:
                win.attributes("-alpha", 0.96)
            except Exception:
                pass
            try:
                win.attributes("-disabled", True)
            except Exception:
                pass
            canvas = tk.Canvas(win, bg=_KEY_COLOR, highlightthickness=0, bd=0, relief="flat")
            canvas.pack(fill="both", expand=True)
            self._win = win
            self._canvas = canvas
            self._make_click_through(win)
            self._apply_colors()
            try:
                self.app.bind("<Configure>", self._on_app_configure, add="+")
                self.app.bind("<FocusIn>", self._on_app_focus, add="+")
                self.app.bind("<Map>", self._on_app_focus, add="+")
                self.app.bind("<Unmap>", self._on_app_configure, add="+")
            except Exception:
                pass
            self._sync_geometry(force=True)
            self._schedule()
        except Exception:
            self._win = None
            self._canvas = None

    def _make_click_through(self, win: tk.Toplevel) -> None:
        if sys.platform != "win32":
            return
        try:
            import ctypes
            user32 = ctypes.windll.user32
            win.update_idletasks()
            hwnd = user32.GetParent(win.winfo_id()) or win.winfo_id()
            get_long = user32.GetWindowLongPtrW
            set_long = user32.SetWindowLongPtrW
            get_long.restype = ctypes.c_longlong
            get_long.argtypes = [ctypes.c_void_p, ctypes.c_int]
            set_long.restype = ctypes.c_longlong
            set_long.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_longlong]
            gwl_exstyle = -20
            ex = get_long(ctypes.c_void_p(hwnd), gwl_exstyle)
            ex |= 0x00000020  # WS_EX_TRANSPARENT (клики проходят сквозь)
            ex |= 0x00080000  # WS_EX_LAYERED
            ex |= 0x08000000  # WS_EX_NOACTIVATE
            ex |= 0x00000080  # WS_EX_TOOLWINDOW
            set_long(ctypes.c_void_p(hwnd), gwl_exstyle, ex)
            user32.SetWindowPos(
                ctypes.c_void_p(hwnd), None, 0, 0, 0, 0,
                0x0001 | 0x0002 | 0x0004 | 0x0010 | 0x0020,  # NOSIZE|NOMOVE|NOZORDER|NOACTIVATE|FRAMECHANGED
            )
            self._hwnd = int(hwnd)
        except Exception:
            pass

    # ------------------------------------------------------------- цвета/частицы
    def _apply_colors(self) -> None:
        try:
            p = self.app.palette
            if luminance(p.page_bg) > 0.5:
                self._dot_colors = [mix(p.page_bg, "#5B8FC7", 0.62), mix(p.page_bg, p.accent, 0.45), "#8FB0D2"]
                self._flake_colors = [mix(p.page_bg, p.accent, 0.65), "#6F9BC8", mix(p.page_bg, "#3E6E9E", 0.65)]
            else:
                self._dot_colors = ["#FFFFFF", mix("#FFFFFF", p.accent, 0.22), "#DCE9FF", "#C8DAF3"]
                self._flake_colors = ["#FFFFFF", mix("#FFFFFF", p.accent, 0.40), "#CFE3FF", mix("#FFFFFF", p.accent, 0.62)]
        except Exception:
            pass

    def refresh_colors(self) -> None:
        self._apply_colors()
        if self._canvas is not None:
            self._respawn_all()

    def set_animated(self, enabled: bool) -> None:
        self.animated = bool(enabled)
        self._last = time.perf_counter()

    def _respawn_all(self) -> None:
        c = self._canvas
        if c is None:
            return
        try:
            c.delete("all")
        except Exception:
            pass
        self._flakes = []
        w, h = self._w, self._h
        if w < 80 or h < 80:
            return
        # немного меньше частиц, чем раньше, — так плавнее и легче для процессора
        count = max(20, min(46, int(w * h / 24000)))
        rng = self._rng
        for i in range(count):
            is_flake = (i % 5 == 0)
            if is_flake:
                size = rng.choice((11, 13, 15, 17, 20))
                glyph = rng.choice(_FLAKE_GLYPHS)
                color = rng.choice(self._flake_colors)
                item = c.create_text(
                    0, 0, text=glyph, fill=color, font=("Segoe UI Symbol", size),
                    anchor="center",
                )
                r = size * 0.55
                flake = {
                    "kind": "flake", "item": item, "x": rng.uniform(-10, w + 10), "y": rng.uniform(-h, h),
                    "r": r, "vy": rng.uniform(16, 34), "drift": rng.uniform(0.4, 1.1),
                    "sway_amp": rng.uniform(12, 26), "sway_speed": rng.uniform(0.7, 1.5),
                    "phase": rng.uniform(0, math.tau),
                }
            else:
                r = rng.uniform(1.2, 3.6)
                color = rng.choice(self._dot_colors)
                item = c.create_oval(0, 0, 0, 0, fill=color, outline="")
                flake = {
                    "kind": "dot", "item": item, "x": rng.uniform(-10, w + 10), "y": rng.uniform(-h, h),
                    "r": r, "vy": rng.uniform(22, 54), "drift": rng.uniform(0.5, 1.3),
                    "sway_amp": rng.uniform(8, 22), "sway_speed": rng.uniform(0.6, 1.6),
                    "phase": rng.uniform(0, math.tau),
                }
            self._flakes.append(flake)
            self._place_flake(flake)

    def _place_flake(self, f: dict[str, Any]) -> None:
        c = self._canvas
        if c is None:
            return
        try:
            if f["kind"] == "dot":
                r = f["r"]
                c.coords(f["item"], f["x"] - r, f["y"] - r, f["x"] + r, f["y"] + r)
            else:
                c.coords(f["item"], f["x"], f["y"])
        except Exception:
            pass

    # ------------------------------------------------------------- геометрия/цикл
    def _on_app_configure(self, _event=None) -> None:
        try:
            self._sync_geometry()
        except Exception:
            pass

    def _on_app_focus(self, _event=None) -> None:
        try:
            if self._win is not None:
                self._win.lift()
            self._sync_geometry(force=True)
        except Exception:
            pass

    def _sync_geometry(self, force: bool = False) -> None:
        win = self._win
        if win is None:
            return
        try:
            state = self.app.state()
            if state in ("iconic", "withdrawn") or not self.app.winfo_viewable():
                if self._visible:
                    win.withdraw()
                    self._visible = False
                return
            w = int(self.app.winfo_width())
            h = int(self.app.winfo_height())
            if w < 80 or h < 80:
                return
            x = int(self.app.winfo_rootx())
            y = int(self.app.winfo_rooty())
            key = (x, y, w, h)
            if not force and key == self._geom and self._visible:
                return
            if self._visible and win.state() == "withdrawn":
                self._visible = False
            self._geom = key
            if not self._visible:
                win.deiconify()
                self._visible = True
            if force:
                try:
                    win.lift()
                except Exception:
                    pass
            win.geometry(f"{w}x{h}+{x}+{y}")
            if w != self._w or h != self._h:
                self._w, self._h = w, h
                try:
                    self._canvas.configure(width=w, height=h)
                except Exception:
                    pass
                self._respawn_all()
        except Exception:
            pass

    def _schedule(self, elapsed: float = 0.0) -> None:
        if self._win is None:
            return
        try:
            if self.animated:
                delay = max(8, int(_FRAME_MS - elapsed * 1000.0))
            else:
                delay = 250
            self._job = self.app.after(delay, self._tick)
        except Exception:
            self._job = None

    def _tick(self) -> None:
        self._job = None
        t0 = time.perf_counter()
        try:
            win = self._win
            if win is None or getattr(self.app, "_closing", False):
                return
            if not win.winfo_exists():
                return
            self._ticks += 1
            # геометрия синхронизируется по событиям окна, а здесь — редкая подстраховка
            if (not self.animated) or self._ticks % 12 == 0:
                self._sync_geometry()
            if not self._visible:
                self._schedule(time.perf_counter() - t0)
                return
            now = time.perf_counter()
            if self.animated:
                dt = min(_MAX_DT, max(0.001, now - self._last))
                self._time += dt
                self._move_flakes(dt)
            self._last = now
            self._schedule(time.perf_counter() - t0)
        except Exception:
            self._job = None

    def _move_flakes(self, dt: float) -> None:
        c = self._canvas
        if c is None:
            return
        w, h = self._w, self._h
        t = self._time
        sin = math.sin
        wind = 15.0 * sin(t * 0.33) + 6.0 * sin(t * 0.87)
        rng = self._rng
        move = c.move
        coords = c.coords
        for f in self._flakes:
            dx = (wind * f["drift"] + sin(t * f["sway_speed"] + f["phase"]) * f["sway_amp"]) * dt
            dy = f["vy"] * dt
            x = f["x"] + dx
            y = f["y"] + dy
            wrapped = False
            if y > h + 20:
                y = -14.0 - rng.random() * 18.0
                x = rng.uniform(-10.0, w + 10.0)
                wrapped = True
            if x < -26:
                x = w + 18.0
                wrapped = True
            elif x > w + 26:
                x = -18.0
                wrapped = True
            f["x"], f["y"] = x, y
            item = f["item"]
            if wrapped:
                if f["kind"] == "dot":
                    r = f["r"]
                    coords(item, x - r, y - r, x + r, y + r)
                else:
                    coords(item, x, y)
            else:
                # move() дешевле, чем каждый раз передавать 4 координаты
                move(item, dx, dy)

    # ------------------------------------------------------------- остановка
    def stop(self) -> None:
        job = self._job
        self._job = None
        if job is not None:
            try:
                self.app.after_cancel(job)
            except Exception:
                pass
        win = self._win
        self._win = None
        self._canvas = None
        if win is not None:
            try:
                win.destroy()
            except Exception:
                pass
