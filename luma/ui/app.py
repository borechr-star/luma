"""The Luma window."""

from __future__ import annotations

import ctypes
import queue
import sys
import time
import tkinter as tk
from pathlib import Path

from .. import APP_NAME, __version__
from ..config import Config
from ..displays import DisplayManager
from ..hotkeys import HotkeyListener
from . import theme
from .widgets import PillButton, Slider

PRESETS = (25, 50, 75, 100)
STEP = 5


def asset_path(*parts: str) -> Path:
    if getattr(sys, "frozen", False):
        base = Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    else:
        base = Path(__file__).resolve().parents[2]
    return base.joinpath(*parts)


class LumaApp:
    WIDTH = 428
    HEIGHT = 340

    def __init__(self, manager: DisplayManager | None = None, force: bool = True,
                 soft_mode: str = "auto") -> None:
        self.manager = manager or DisplayManager(force=force, soft_mode=soft_mode)
        if not len(self.manager):
            raise RuntimeError("没有找到可调节的显示器")

        self.config = Config()
        last = int(self.config.data.get("last_index", 0) or 0)
        self.index = max(0, min(last, len(self.manager) - 1))
        self._last_write = 0.0

        self.root = tk.Tk()
        self.root.title(APP_NAME)
        self.root.configure(bg=theme.BG)
        self.root.geometry(f"{self.WIDTH}x{self.HEIGHT}")
        self.root.resizable(False, False)
        self.root.protocol("WM_DELETE_WINDOW", self.quit)

        self.events: "queue.Queue[str]" = queue.Queue()
        self.hotkeys = HotkeyListener(self.events)
        self.hotkey_ok = False

        self._build()
        self._apply_window_style()
        self._center()

        if self.config.data.get("hotkeys", True):
            self.hotkey_ok = self.hotkeys.start()

        self._select(self.index, initial=True)
        self._bind_keys()
        self.root.after(80, self._poll_events)

    # ------------------------------------------------------------------
    # window chrome
    def _apply_window_style(self) -> None:
        self.root.update_idletasks()
        icon = asset_path("assets", "icon.ico")
        if icon.exists():
            try:
                self.root.iconbitmap(default=str(icon))
            except Exception:
                pass
        try:
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            enabled = ctypes.c_int(1)
            for attribute in (20, 19):  # DWMWA_USE_IMMERSIVE_DARK_MODE (new / old)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(
                    hwnd, attribute, ctypes.byref(enabled), ctypes.sizeof(enabled)
                )
        except Exception:
            pass

    def _center(self) -> None:
        self.root.update_idletasks()
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        x = int((screen_w - self.WIDTH) / 2)
        y = int((screen_h - self.HEIGHT) / 3)
        self.root.geometry(f"{self.WIDTH}x{self.HEIGHT}+{x}+{y}")

    # ------------------------------------------------------------------
    # layout
    def _build(self) -> None:
        header = tk.Frame(self.root, bg=theme.BG)
        header.pack(fill="x", padx=24, pady=(18, 0))

        brand = tk.Label(header, text="LUMA", bg=theme.BG, fg=theme.TEXT,
                         font=(theme.FONT_SEMI, 12))
        brand.pack(side="left")

        dot = tk.Label(header, text="●", bg=theme.BG, fg=theme.ACCENT,
                       font=(theme.FONT, 7))
        dot.pack(side="left", padx=(6, 0), pady=(4, 0))

        version = tk.Label(header, text=f"v{__version__}", bg=theme.BG, fg=theme.FAINT,
                           font=(theme.FONT, 8))
        version.pack(side="right", pady=(3, 0))

        self.tabs = tk.Frame(self.root, bg=theme.BG)
        self.tab_buttons: list[PillButton] = []
        if len(self.manager) > 1:
            self.tabs.pack(fill="x", padx=24, pady=(14, 0))
            for position, display in enumerate(self.manager.displays):
                button = PillButton(
                    self.tabs, text=f"显示器 {position + 1}", width=92, height=24,
                    command=lambda i=position: self._select(i),
                )
                button.pack(side="left", padx=(0, 6))
                self.tab_buttons.append(button)

        self.hero = tk.Canvas(self.root, width=self.WIDTH - 48, height=118,
                             bg=theme.BG, highlightthickness=0, bd=0)
        self.hero.pack(fill="x", padx=24, pady=(12, 0))
        hero_w = self.WIDTH - 48
        centre = hero_w / 2
        self._name_id = self.hero.create_text(
            2, 8, anchor="nw", text="", fill=theme.MUTED, font=(theme.FONT, 9))
        self._num_id = self.hero.create_text(
            centre + 2, 100, anchor="se", text="70", fill=theme.TEXT,
            font=(theme.FONT_LIGHT, 58))
        self._pct_id = self.hero.create_text(
            centre + 7, 95, anchor="sw", text="%", fill=theme.FAINT,
            font=(theme.FONT, 14))
        self.hero.create_line(2, 112, hero_w - 2, 112, fill=theme.TRACK)

        self.slider = Slider(self.root, command=self._on_slider,
                             width=self.WIDTH - 48, height=44)
        self.slider.pack(padx=24, pady=(6, 0))

        presets = tk.Frame(self.root, bg=theme.BG)
        presets.pack(fill="x", padx=24, pady=(12, 0))
        for value in PRESETS:
            button = PillButton(presets, text=f"{value}%", width=72, height=26,
                                command=lambda v=value: self._jump(v))
            button.pack(side="left", padx=(0, 8))

        footer = tk.Frame(self.root, bg=theme.BG)
        footer.pack(fill="x", padx=24, side="bottom", pady=(0, 16))
        self.status = tk.Label(footer, text="", bg=theme.BG, fg=theme.FAINT,
                               font=(theme.FONT, 8), anchor="w")
        self.status.pack(side="left")
        self.hint = tk.Label(footer, text="", bg=theme.BG, fg=theme.FAINT,
                             font=(theme.FONT, 8), anchor="e")
        self.hint.pack(side="right")

    def _bind_keys(self) -> None:
        self.root.bind("<Up>", lambda _e: self._nudge(STEP))
        self.root.bind("<Right>", lambda _e: self._nudge(STEP))
        self.root.bind("<Down>", lambda _e: self._nudge(-STEP))
        self.root.bind("<Left>", lambda _e: self._nudge(-STEP))
        self.root.bind("<Home>", lambda _e: self._jump(100))
        self.root.bind("<End>", lambda _e: self._jump(0))
        self.root.bind("<Escape>", lambda _e: self.root.iconify())
        self.root.bind("<FocusIn>", self._on_focus)

    # ------------------------------------------------------------------
    # display handling
    @property
    def current(self):
        return self.manager.displays[self.index]

    def _select(self, index: int, initial: bool = False) -> None:
        self.index = max(0, min(index, len(self.manager) - 1))
        display = self.current

        for position, button in enumerate(self.tab_buttons):
            button.set_active(position == self.index)

        self.hero.itemconfigure(self._name_id, text=display.name)
        value = display.read()
        if value < 0:
            value = display.percent
        display.percent = value
        self.slider.set(value)
        self._paint_value(value)

        detail = display.detail or display.method
        self.status.configure(text=f"{display.method} · {detail}")
        if self.hotkey_ok:
            self.hint.configure(text=f"{self.hotkeys.label} 全局调节")
        else:
            self.hint.configure(text="↑ ↓ 调节")

        self.config.data["last_index"] = self.index
        if not initial:
            self.config.save()

    def _paint_value(self, value: int) -> None:
        self.hero.itemconfigure(self._num_id, text=str(int(value)))

    def _on_focus(self, _event=None) -> None:
        value = self.current.read()
        if value >= 0 and abs(value - self.slider.value) > 1:
            self.slider.set(value)
            self._paint_value(value)

    # ------------------------------------------------------------------
    # writing
    def _apply(self, value: int, final: bool) -> None:
        value = max(0, min(100, int(value)))
        display = self.current
        now = time.monotonic()
        if final or now - self._last_write >= 0.03:
            ok = display.write(value)
            self._last_write = now
            if ok:
                display.percent = value
                display.sync_labels()
                self.status.configure(text=f"{display.method} · {display.detail}")
            else:
                self.status.configure(text=f"{display.method} · 写入失败，尝试刷新")
        if final:
            self.config.remember(display.key, value)
            self.config.save()

    def _on_slider(self, value: int, final: bool) -> None:
        self._paint_value(value)
        self._apply(value, final)

    def _jump(self, value: int) -> None:
        self.slider.set(value)
        self._paint_value(value)
        self._apply(value, True)

    def _nudge(self, delta: int) -> None:
        value = max(0, min(100, self.slider.value + delta))
        self._jump(value)

    # ------------------------------------------------------------------
    # hotkeys
    def _poll_events(self) -> None:
        try:
            while True:
                action = self.events.get_nowait()
                self._nudge(STEP if action == "up" else -STEP)
        except queue.Empty:
            pass
        self.root.after(80, self._poll_events)

    # ------------------------------------------------------------------
    def quit(self) -> None:
        try:
            self.config.save()
        except Exception:
            pass
        try:
            self.hotkeys.stop()
        except Exception:
            pass
        try:
            self.manager.close()
        except Exception:
            pass
        self.root.destroy()

    def run(self) -> int:
        self.root.mainloop()
        return 0
