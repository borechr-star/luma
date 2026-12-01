"""A small always-on-top brightness button that lives next to the taskbar.

Windows 11 likes to bury new notification-area icons in the ``^`` overflow,
and some shells never deliver clicks for them.  This button is our own window,
so it is always visible and always clickable: left click opens the brightness
panel, right click opens the same menu as the tray icon (including "quit").
"""

from __future__ import annotations

import ctypes
import tkinter as tk
from ctypes import byref
from ctypes import wintypes as w

from . import theme
from .flyout import _work_area

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

_user32.SetWindowPos.argtypes = [w.HWND, w.HWND, ctypes.c_int, ctypes.c_int,
                                 ctypes.c_int, ctypes.c_int, w.UINT]
_user32.GetParent.argtypes = [w.HWND]
_user32.GetParent.restype = w.HWND
_gdi32.CreateRoundRectRgn.restype = w.HRGN
_gdi32.CreateRoundRectRgn.argtypes = [ctypes.c_int] * 6
_user32.SetWindowRgn.argtypes = [w.HWND, w.HRGN, w.BOOL]

_HWND_TOPMOST = -1
_SWP = 0x0001 | 0x0002 | 0x0010 | 0x0040  # NOSIZE|NOMOVE|NOACTIVATE|SHOWWINDOW


class DockButton:
    WIDTH = 116
    HEIGHT = 36

    def __init__(self, app, on_left, on_menu, on_double) -> None:
        self.app = app
        self._on_left = on_left
        self._on_menu = on_menu
        self._on_double = on_double
        self._drag = None
        self._moved = False

        self.window = tk.Toplevel(app.root)
        self.window.overrideredirect(True)
        self.window.attributes("-topmost", True)
        self.window.configure(bg=theme.SURFACE)

        self.canvas = tk.Canvas(self.window, width=self.WIDTH, height=self.HEIGHT,
                                bg=theme.SURFACE, highlightthickness=0, bd=0)
        self.canvas.pack()
        self._sun = self.canvas.create_text(24, self.HEIGHT // 2, text="☀",
                                            fill=theme.ACCENT,
                                            font=(theme.FONT, 12))
        self._label = self.canvas.create_text(70, self.HEIGHT // 2, text="100%",
                                              fill=theme.TEXT,
                                              font=(theme.FONT_SEMI, 10))

        self.canvas.bind("<ButtonPress-1>", self._press)
        self.canvas.bind("<B1-Motion>", self._motion)
        self.canvas.bind("<ButtonRelease-1>", self._release)
        self.canvas.bind("<Button-3>", self._menu)
        self.canvas.bind("<Double-Button-1>", lambda _e: self._on_double())

        saved = app.config.data.get("dock_pos")
        if isinstance(saved, (list, tuple)) and len(saved) == 2:
            x, y = int(saved[0]), int(saved[1])
        else:
            left, top, right, bottom = _work_area()
            x = right - self.WIDTH - 18
            y = bottom - self.HEIGHT - 12
        self.window.geometry(f"{self.WIDTH}x{self.HEIGHT}+{x}+{y}")
        self.window.bind("<Map>", lambda _e: self._raise())
        self.window.after(30, self._shape)
        self.window.after(80, self._raise)

    # ------------------------------------------------------------------
    def _shape(self) -> None:
        try:
            hwnd = _user32.GetParent(self.window.winfo_id())
            region = _gdi32.CreateRoundRectRgn(0, 0, self.WIDTH + 1, self.HEIGHT + 1, 18, 18)
            _user32.SetWindowRgn(hwnd, region, True)
        except Exception:
            pass

    def _raise(self) -> None:
        try:
            hwnd = _user32.GetParent(self.window.winfo_id())
            _user32.SetWindowPos(hwnd, _HWND_TOPMOST, 0, 0, 0, 0, _SWP)
        except Exception:
            pass

    # ------------------------------------------------------------------
    def set_brightness(self, value: int) -> None:
        self.canvas.itemconfigure(self._label, text=f"{value}%")

    def place(self, x: int, y: int) -> None:
        self.window.geometry(f"+{x}+{y}")

    def destroy(self) -> None:
        try:
            self.window.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------------
    def _press(self, event) -> None:
        self._drag = (event.x_root, event.y_root, self.window.winfo_x(), self.window.winfo_y())
        self._moved = False

    def _motion(self, event) -> None:
        if not self._drag:
            return
        sx, sy, wx, wy = self._drag
        dx, dy = event.x_root - sx, event.y_root - sy
        if abs(dx) + abs(dy) > 6:
            self._moved = True
        if self._moved:
            self.place(wx + dx, wy + dy)

    def _release(self, event) -> None:
        if self._moved:
            x, y = self.window.winfo_x(), self.window.winfo_y()
            self.app.config.data["dock_pos"] = [x, y]
            self.app.config.save()
        else:
            self._on_left()
        self._drag = None

    def _menu(self, event) -> None:
        self._on_menu(event.x_root, event.y_root)
