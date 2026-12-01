"""The little brightness panel that pops up from the taskbar tray icon."""

from __future__ import annotations

import ctypes
import time
import tkinter as tk
from ctypes import byref
from ctypes import wintypes as w

from . import theme
from .widgets import PillButton, Slider

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

_user32.MonitorFromPoint.restype = w.HMONITOR
_user32.MonitorFromPoint.argtypes = [w.POINT, w.DWORD]
_user32.GetMonitorInfoW.argtypes = [w.HMONITOR, ctypes.c_void_p]
_gdi32.CreateRoundRectRgn.restype = w.HRGN
_gdi32.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
_user32.SetWindowRgn.argtypes = [w.HWND, w.HRGN, w.BOOL]
_user32.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
_user32.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, w.UINT]

_HWND_TOPMOST = -1
_SWP_FLAGS = 0x0001 | 0x0002 | 0x0010 | 0x0040  # NOSIZE|NOMOVE|NOACTIVATE|SHOWWINDOW

_MONITOR_DEFAULTTONEAREST = 2
PRESETS = (25, 50, 75, 100)


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT),
                ("rcWork", w.RECT), ("dwFlags", w.DWORD)]


def _work_area() -> tuple[int, int, int, int]:
    """Work area of the monitor the mouse is on."""

    point = w.POINT()
    try:
        _user32.GetCursorPos(byref(point))
    except Exception:
        point.x = point.y = 0
    monitor = _user32.MonitorFromPoint(point, _MONITOR_DEFAULTTONEAREST)
    info = _MONITORINFO()
    info.cbSize = ctypes.sizeof(info)
    if monitor and _user32.GetMonitorInfoW(monitor, byref(info)):
        rect = info.rcWork
        return (rect.left, rect.top, rect.right, rect.bottom)
    width = _user32.GetSystemMetrics(0)
    height = _user32.GetSystemMetrics(1)
    return (0, 0, width, height - 48)


class TrayFlyout:
    """Borderless panel anchored to the bottom-right corner of the tray."""

    WIDTH = 320
    HEIGHT = 192

    def __init__(self, app) -> None:
        self.app = app
        self.window = tk.Toplevel(app.root)
        self.window.withdraw()
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.configure(bg=theme.SURFACE)
        self.window.withdraw()

        self._visible = False
        self._shown_at = 0.0
        self._outside_hits = 0
        self._entered = False
        self._build()
        self.window.bind("<Escape>", lambda _e: self.hide())
        self.window.bind("<Left>", lambda _e: self._step(-5))
        self.window.bind("<Right>", lambda _e: self._step(5))
        self.window.bind("<Home>", lambda _e: self._jump(100))
        self.window.bind("<End>", lambda _e: self._jump(0))

    # ------------------------------------------------------------------
    def _build(self) -> None:
        outer = tk.Frame(self.window, bg=theme.SURFACE)
        outer.pack(fill="both", expand=True)

        header = tk.Frame(outer, bg=theme.SURFACE)
        header.pack(fill="x", padx=18, pady=(14, 0))
        tk.Label(header, text="亮度", bg=theme.SURFACE, fg=theme.MUTED,
                 font=(theme.FONT, 9)).pack(side="left")
        close = tk.Label(header, text="✕", bg=theme.SURFACE, fg=theme.FAINT,
                         font=(theme.FONT, 9), cursor="hand2")
        close.pack(side="right")
        close.bind("<Button-1>", lambda _e: self.hide())
        self.name_label = tk.Label(header, text="", bg=theme.SURFACE, fg=theme.FAINT,
                                   font=(theme.FONT, 8), anchor="e", cursor="hand2")
        self.name_label.pack(side="right", padx=(0, 10))
        self.name_label.bind("<Button-1>", lambda _e: self.app.cycle_display())

        value_row = tk.Frame(outer, bg=theme.SURFACE)
        value_row.pack(fill="x", padx=18, pady=(2, 0))
        self.value_label = tk.Label(value_row, text="100", bg=theme.SURFACE, fg=theme.TEXT,
                                    font=(theme.FONT_LIGHT, 30), anchor="w")
        self.value_label.pack(side="left")
        tk.Label(value_row, text="%", bg=theme.SURFACE, fg=theme.FAINT,
                 font=(theme.FONT, 11)).pack(side="left", padx=(4, 0), pady=(10, 0))

        self.slider = Slider(outer, command=self._on_slider,
                             width=self.WIDTH - 36, height=34, bg=theme.SURFACE)
        self.slider.pack(padx=18, pady=(2, 0))

        presets = tk.Frame(outer, bg=theme.SURFACE)
        presets.pack(fill="x", padx=18, pady=(8, 12))
        for value in PRESETS:
            PillButton(presets, text=f"{value}%", width=66, height=24, bg=theme.SURFACE,
                       command=lambda v=value: self._jump(v)).pack(side="left", padx=(0, 8))

    # ------------------------------------------------------------------
    def _on_slider(self, value: int, final: bool) -> None:
        self.value_label.configure(text=str(int(value)))
        self.app.set_brightness(value, final, source="flyout")

    def _jump(self, value: int) -> None:
        self.slider.set(value)
        self.value_label.configure(text=str(value))
        self.app.set_brightness(value, True, source="flyout")

    def _step(self, delta: int) -> None:
        self._jump(max(0, min(100, self.slider.value + delta)))

    def _on_enter(self, _event=None) -> None:
        self._entered = True
        self._outside_hits = 0

    def watch_cursor(self) -> bool:
        """Hide once the pointer has left a panel the user actually entered."""

        if not self._visible or self.slider._drag:
            return self._visible
        if time.monotonic() - self._shown_at < 0.35:
            return self._visible
        try:
            x, y = self.window.winfo_pointerxy()
            left = self.window.winfo_rootx()
            top = self.window.winfo_rooty()
            right = left + self.window.winfo_width()
            bottom = top + self.window.winfo_height()
        except Exception:
            return self._visible
        if left <= x <= right and top <= y <= bottom:
            # Polling, not <Enter>: a Toplevel can emit a phantom Enter while it
            # is still moving to its final position, and that used to close the
            # panel right after opening it.
            self._entered = True
            self._outside_hits = 0
            return True
        if not self._entered:
            return self._visible
        self._outside_hits += 1
        if self._outside_hits >= 5:      # ~0.4 s after leaving the panel
            self.hide()
        return self._visible

    # ------------------------------------------------------------------
    @property
    def visible(self) -> bool:
        return self._visible

    def rect(self) -> tuple[int, int, int, int]:
        try:
            left = self.window.winfo_rootx()
            top = self.window.winfo_rooty()
            return (left, top, left + self.window.winfo_width(), top + self.window.winfo_height())
        except Exception:
            return (0, 0, 0, 0)

    def refresh(self) -> None:
        value = self.app.brightness()
        self.slider.set(value)
        self.value_label.configure(text=str(value))
        self.name_label.configure(text=self.app.display_caption())

    def show(self) -> None:
        self.refresh()
        self.window.update_idletasks()
        left, top, right, bottom = _work_area()
        width, height = self.WIDTH, self.HEIGHT
        clearance = 12
        dock = getattr(self.app, "dock", None)
        if dock is not None:
            try:
                # Keep the panel clear of the little dock button in the corner.
                if dock.window.winfo_rootx() + dock.WIDTH > right - width:
                    clearance += dock.HEIGHT + 8
            except Exception:
                pass
        x = max(left + 8, right - width - 12)
        y = max(top + 8, bottom - height - clearance)
        self.window.geometry(f"{width}x{height}+{x}+{y}")
        self.window.deiconify()
        self.window.lift()
        self._round_corners()
        self._shown_at = time.monotonic()
        self._outside_hits = 0
        self._entered = False
        self._visible = True
        try:
            hwnd = ctypes.windll.user32.GetParent(self.window.winfo_id())
            _user32.SetWindowPos(w.HWND(hwnd), w.HWND(_HWND_TOPMOST), 0, 0, 0, 0, _SWP_FLAGS)
        except Exception:
            pass
        try:
            self.window.focus_force()
        except Exception:
            pass

    def toggle(self) -> None:
        self.hide() if self._visible else self.show()

    def hide(self) -> None:
        if not self._visible:
            return
        self._visible = False
        self._outside_hits = 0
        self.window.withdraw()

    def _round_corners(self) -> None:
        try:
            hwnd = ctypes.windll.user32.GetParent(self.window.winfo_id())
            region = _gdi32.CreateRoundRectRgn(0, 0, self.WIDTH + 1, self.HEIGHT + 1, 18, 18)
            _user32.SetWindowRgn(hwnd, region, True)
        except Exception:
            pass
