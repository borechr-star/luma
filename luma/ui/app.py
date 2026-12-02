"""The Luma window."""

from __future__ import annotations

import ctypes
import os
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
from .dock import DockButton
from .flyout import TrayFlyout
from .popup import PopupMenu
from .tray import TrayIcon
from .widgets import PillButton, Slider

PRESETS = (25, 50, 75, 100)
STEP = 5


def _dbg(msg: str) -> None:
    if not os.environ.get("LUMA_TRAY_DEBUG"):
        return
    try:
        with open(os.path.join(os.environ.get("TEMP", "."), "luma_click.log"),
                  "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%H:%M:%S')} {msg}\n")
    except Exception:
        pass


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
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        self.events: "queue.Queue[str]" = queue.Queue()
        self.hotkeys = HotkeyListener(self.events)
        self.hotkey_ok = False
        self.flyout: TrayFlyout | None = None
        self.tray: TrayIcon | None = None
        self.tray_ok = False
        self.menu: PopupMenu | None = None
        self._menu_box: tuple[int, int, int, int] | None = None
        self._pending_click: tuple[int, int] | None = None
        self.flyout_enabled = bool(self.config.data.get("flyout_enabled", True))
        self.dock: DockButton | None = None
        self.dock_enabled = bool(self.config.data.get("dock_enabled", True))

        self._build()
        self._apply_window_style()
        self._center()
        # 1.3.4: there is no main window any more. The root is only the hidden
        # owner of the menu / flyout; the tray icon and the dock button are the UI.
        self.root.withdraw()

        if self.config.data.get("hotkeys", True):
            self.hotkey_ok = self.hotkeys.start()

        self._select(self.index, initial=True)
        self._bind_keys()
        self._init_tray()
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

        self.flyout_toggle = PillButton(
            footer, text="", width=84, height=22, font_size=8,
            active=self.flyout_enabled, command=self._toggle_flyout_enabled)
        self.flyout_toggle.pack(side="right", padx=(0, 12))
        self._refresh_flyout_toggle()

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
    # tray
    def _init_tray(self) -> None:
        try:
            self.flyout = TrayFlyout(self)
            icon = asset_path("assets", "icon.ico")
            self.tray = TrayIcon(icon, tooltip=f"Luma · {self.brightness()}%",
                                 dispatch=lambda action: self.events.put(f"tray-{action}"),
                                 on_click=lambda x, y: self.events.put(f"click:{x},{y}"))
            self.tray_ok = self.tray.start()
            if self.tray_ok and not self.config.data.get("tray_hint_shown", False):
                self.config.data["tray_hint_shown"] = True
                self.config.save()
                self.root.after(600, lambda: self.tray.notify(
                    "Luma 已在后台运行",
                    "点屏幕右下角的 ☀ 按钮调亮度；右键它可退出。Ctrl+Alt+B 也能直接开面板。"))
        except Exception:
            self.tray_ok = False
        self._init_dock()

    # ------------------------------------------------------------------
    def _init_dock(self) -> None:
        if not self.dock_enabled:
            return
        try:
            self.dock = DockButton(self, on_left=self._toggle_flyout,
                                   on_menu=self._show_menu_at, on_double=self.show_main)
            self.dock.set_brightness(self.brightness())
        except Exception:
            self.dock = None

    def _dock_menu_label(self) -> str:
        return f"桌面按钮：{'开' if self.dock_enabled else '关'}"

    def _toggle_dock(self) -> None:
        self._set_dock_enabled(not self.dock_enabled)

    def _set_dock_enabled(self, enabled: bool) -> None:
        self.dock_enabled = enabled
        self.config.data["dock_enabled"] = enabled
        self.config.save()
        if enabled and self.dock is None:
            self._init_dock()
        elif not enabled and self.dock is not None:
            self.dock.destroy()
            self.dock = None

    def open_taskbar_settings(self) -> None:
        try:
            import os
            os.startfile("ms-settings:taskbar")
        except Exception:
            pass

    def _menu_rect(self):
        """Screen box of the posted popup menu, or None when it is not up."""

        return self._menu_box

    def _unpost_menu(self) -> None:
        self._menu_box = None
        menu, self.menu = self.menu, None
        if menu is None:
            return
        try:
            menu.destroy()
        except Exception:
            pass

    def _on_global_click(self, x: int, y: int) -> None:
        """Dismiss the flyout / menu when the user clicks elsewhere."""

        _dbg(f"click {x},{y} box={self._menu_box}")
        rect = self._menu_rect()
        if rect is not None:
            if not (rect[0] <= x <= rect[2] and rect[1] <= y <= rect[3]):
                self._unpost_menu()
            return

        if self.flyout is None or not self.flyout.visible:
            return
        left, top, right, bottom = self.flyout.rect()
        if left <= x <= right and top <= y <= bottom:
            return
        if self.tray is not None:
            tleft, ttop, tright, tbottom = self.tray.tray_rect()
            if tleft or ttop:
                if tleft - 8 <= x <= tright + 8 and ttop - 8 <= y <= tbottom + 8:
                    return
        rect = self._dock_rect()
        if rect is not None:
            if rect[0] - 8 <= x <= rect[2] + 8 and rect[1] - 8 <= y <= rect[3] + 8:
                return
        # Wait a beat: a click on the tray icon also produces a tray callback, and
        # that one toggles the panel instead of dismissing it.
        self._pending_click = (x, y)
        self.root.after(140, self._flush_click)

    def _flush_click(self) -> None:
        pending, self._pending_click = self._pending_click, None
        if pending is None or self.flyout is None or not self.flyout.visible:
            return
        x, y = pending
        left, top, right, bottom = self.flyout.rect()
        if left <= x <= right and top <= y <= bottom:
            return
        self.flyout.hide()

    def _toggle_flyout(self) -> None:
        self._pending_click = None
        self._unpost_menu()
        if not self.flyout_enabled:
            return
        if self.flyout is not None:
            self.flyout.toggle()

    def open_panel(self) -> None:
        if not self.flyout_enabled:
            return
        if self.flyout is not None and not self.flyout.visible:
            self.flyout.show()

    def cycle_display(self) -> None:
        if len(self.manager) < 2:
            return
        self._select((self.index + 1) % len(self.manager))
        if self.flyout is not None:
            self.flyout.refresh()
        if self.dock is not None:
            self.dock.set_brightness(self.brightness())

    def _flyout_menu_label(self) -> str:
        return f"亮度浮窗：{'开' if self.flyout_enabled else '关'}"

    def _toggle_flyout_enabled(self) -> None:
        self._set_flyout_enabled(not self.flyout_enabled)

    def _set_flyout_enabled(self, enabled: bool) -> None:
        self.flyout_enabled = enabled
        self.config.data["flyout_enabled"] = enabled
        self.config.save()
        if not enabled and self.flyout is not None:
            self.flyout.hide()
        self._refresh_flyout_toggle()

    def _refresh_flyout_toggle(self) -> None:
        if not hasattr(self, "flyout_toggle"):
            return
        self.flyout_toggle._text = f"浮窗 · {'开' if self.flyout_enabled else '关'}"
        self.flyout_toggle.set_active(self.flyout_enabled)
        self.flyout_toggle._render()

    def _show_menu(self) -> None:
        self._show_menu_at(None, None)

    def _menu_items(self):
        return [
            (self._flyout_menu_label(), self._toggle_flyout_enabled),
            (self._dock_menu_label(), self._toggle_dock),
            ("任务栏图标设置", self.open_taskbar_settings),
            None,
            ("恢复 100%", lambda: self.set_brightness(100, True)),
            None,
            ("完全退出 Luma", self.quit),
        ]

    def _show_menu_at(self, x=None, y=None) -> None:
        if x is None or y is None:
            if self.tray is None:
                return
            x, y = self.tray.cursor_pos()
        self._unpost_menu()
        try:
            self.menu = PopupMenu(self.root, self._menu_items(),
                                  on_close=lambda: setattr(self, "_menu_box", None))
            self._menu_box = self.menu.post(int(x), int(y))
        except Exception as exc:
            _dbg(f"menu: error {exc!r}")
            self._menu_box = None
            self.menu = None

    def _dock_rect(self):
        if self.dock is None:
            return None
        try:
            w = self.dock.window
            return (w.winfo_rootx(), w.winfo_rooty(),
                    w.winfo_rootx() + w.winfo_width(), w.winfo_rooty() + w.winfo_height())
        except Exception:
            return None

    def show_main(self) -> None:
        self.open_panel()

    def _on_close(self) -> None:
        if self.config.data.get("close_to_tray", True) and self.tray_ok:
            self.flyout.hide() if self.flyout else None
            self.root.withdraw()
        else:
            self.quit()

    # ------------------------------------------------------------------
    # values shared with the flyout
    def brightness(self) -> int:
        value = self.current.read()
        if value < 0:
            value = self.current.percent
        return int(value)

    def display_caption(self) -> str:
        display = self.current
        channel = (display.detail or display.method).split(" · ")[0]
        return f"显示器 {self.index + 1} · {channel}"

    def set_brightness(self, value: int, final: bool = True, source: str = "") -> None:
        value = max(0, min(100, int(value)))
        self.slider.set(value)
        self._paint_value(value)
        self._apply(value, final)
        if source != "flyout" and self.flyout is not None and self.flyout.visible:
            self.flyout.refresh()
        if self.tray is not None:
            self.tray.set_tooltip(f"Luma · {value}%")
        if self.dock is not None:
            self.dock.set_brightness(value)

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
        if getattr(self, "dock", None) is not None:
            self.dock.set_brightness(value)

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
        self.set_brightness(value, final, source="main")

    def _jump(self, value: int) -> None:
        self.set_brightness(value, True, source="main")

    def _nudge(self, delta: int) -> None:
        value = max(0, min(100, self.slider.value + delta))
        self._jump(value)

    # ------------------------------------------------------------------
    # hotkeys
    def _poll_events(self) -> None:
        try:
            while True:
                action = self.events.get_nowait()
                if os.environ.get("LUMA_TRAY_DEBUG"):
                    try:
                        with open(os.path.join(os.environ.get("TEMP", "."), "luma_click.log"),
                                  "a", encoding="utf-8") as fh:
                            fh.write(f"{time.strftime('%H:%M:%S')} ev {action}\n")
                    except Exception:
                        pass
                if action == "up":
                    self._nudge(STEP)
                elif action == "down":
                    self._nudge(-STEP)
                elif action == "tray-left":
                    self._toggle_flyout()
                elif action == "tray-right":
                    self._show_menu()
                elif action == "panel":
                    self._toggle_flyout()
                elif action.startswith("click:"):
                    try:
                        cx, cy = action[6:].split(",")
                        self._on_global_click(int(cx), int(cy))
                    except ValueError:
                        pass
        except queue.Empty:
            pass
        except Exception as exc:  # a broken action must not stop the pump
            if os.environ.get("LUMA_TRAY_DEBUG"):
                try:
                    with open(os.path.join(os.environ.get("TEMP", "."), "luma_click.log"),
                              "a", encoding="utf-8") as fh:
                        fh.write(f"{time.strftime('%H:%M:%S')} poll error {exc!r}\n")
                except Exception:
                    pass
        try:
            if self.flyout is not None:
                self.flyout.watch_cursor()
        except Exception:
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
        if self.tray is not None:
            try:
                self.tray.stop()
            except Exception:
                pass
        if self.dock is not None:
            self.dock.destroy()
        try:
            self.manager.close()
        except Exception:
            pass
        self.root.destroy()

    def run(self) -> int:
        self.root.mainloop()
        return 0
