"""A tiny dark popup menu.

``tk.Menu`` grabs the pointer and runs its own event loop while posted.  When
the menu is opened from a hidden root window, the click that should close it
often lands on another application and never reaches Tk, so the loop never
returns and the whole app freezes behind a stuck menu.  This widget is a plain
Toplevel: no grab, no nested loop, dismissed by the caller (Luma already has a
global mouse hook) or by picking an item.
"""

from __future__ import annotations

import tkinter as tk

from . import theme
from .flyout import _work_area


class PopupMenu:
    ROW_HEIGHT = 28
    SEP_HEIGHT = 9
    PAD_TOP = 5
    PAD_BOTTOM = 5
    PAD_X = 14

    def __init__(self, master: tk.Misc, items, on_close=None) -> None:
        """``items`` is a sequence of ``(label, callback)`` or ``None`` (divider)."""

        self._items = list(items)
        self._on_close = on_close
        self.window = tk.Toplevel(master)
        self.window.overrideredirect(True)
        self.window.configure(bg=theme.TRACK)
        self.window.attributes("-topmost", True)

        body = tk.Frame(self.window, bg=theme.SURFACE)
        body.pack(padx=1, pady=1, fill="both", expand=True)
        self._body = body

        widest = 8
        for item in self._items:
            if item is not None:
                widest = max(widest, len(item[0]))
        width = max(150, widest * 13 + self.PAD_X * 2)
        self._width = width

        height = self.PAD_TOP + self.PAD_BOTTOM
        for item in self._items:
            if item is None:
                tk.Frame(body, bg=theme.TRACK, height=1).pack(fill="x", padx=8, pady=3)
                height += 7
                continue
            label, command = item
            row = tk.Label(body, text=label, anchor="w", bg=theme.SURFACE,
                           fg=theme.TEXT, font=(theme.FONT, 9), padx=0, pady=6)
            row.pack(fill="x", padx=1)
            row.configure(width=0)
            row.bind("<Enter>", lambda _e, r=row: r.configure(bg=theme.SURFACE_HI))
            row.bind("<Leave>", lambda _e, r=row: r.configure(bg=theme.SURFACE))
            row.bind("<ButtonRelease-1>", lambda _e, c=command: self._invoke(c))
            height += self.ROW_HEIGHT
        self._height = height
        body.configure(width=width)

    # ------------------------------------------------------------------
    def post(self, x: int, y: int) -> tuple[int, int, int, int]:
        """Show the menu with its top-left corner at ``x``/``y``."""

        screen_w = self.window.winfo_screenwidth()
        screen_h = self.window.winfo_screenheight()
        try:
            left, top, right, bottom = _work_area()
            screen_w, screen_h = right, bottom
        except Exception:
            left = top = 0
        x = max(left, min(int(x), screen_w - self._width - 4))
        y = max(top, min(int(y), screen_h - self._height - 4))
        self.window.geometry(f"{self._width}x{self._height}+{x}+{y}")
        self.window.deiconify()
        self.window.lift()
        self.window.update_idletasks()
        return (x, y, x + self._width, y + self._height)

    def destroy(self) -> None:
        try:
            self.window.destroy()
        except Exception:
            pass

    # ------------------------------------------------------------------
    def _invoke(self, command) -> None:
        self.destroy()
        if self._on_close is not None:
            try:
                self._on_close()
            except Exception:
                pass
        try:
            command()
        except Exception:
            pass
