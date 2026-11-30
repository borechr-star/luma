"""System-wide hotkeys (Ctrl+Alt+Up / Ctrl+Alt+Down) via RegisterHotKey."""

from __future__ import annotations

import ctypes
import queue
import threading
from ctypes import byref
from ctypes import wintypes as w

MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_NOREPEAT = 0x4000
WM_HOTKEY = 0x0312
WM_QUIT = 0x0012

VK_UP = 0x26
VK_DOWN = 0x28
VK_PRIOR = 0x21
VK_NEXT = 0x22

_HOTKEY_UP = 0xA001
_HOTKEY_DOWN = 0xA002

# Ctrl+Alt+Up/Down is the classic combination, but Intel graphics drivers grab
# it for screen rotation, so we fall back to other layouts.
CANDIDATES = (
    ("Ctrl+Alt+↑ ↓", MOD_CONTROL | MOD_ALT, VK_UP, VK_DOWN),
    ("Ctrl+Alt+PgUp PgDn", MOD_CONTROL | MOD_ALT, VK_PRIOR, VK_NEXT),
    ("Ctrl+Alt+Shift+↑ ↓", MOD_CONTROL | MOD_ALT | MOD_SHIFT, VK_UP, VK_DOWN),
)


class HotkeyListener:
    """Owns a message-loop thread that turns hotkeys into queue events."""

    def __init__(self, events: "queue.Queue[str]") -> None:
        self.events = events
        self.available = False
        self.label = ""
        self._thread: threading.Thread | None = None
        self._thread_id: int | None = None
        self._running = False
        self._registered: tuple[int, int, int] | None = None

    # ------------------------------------------------------------------
    def start(self) -> bool:
        if self._running:
            return self.available
        self._running = True
        self._thread = threading.Thread(target=self._run, name="luma-hotkeys", daemon=True)
        self._thread.start()
        self._thread.join(timeout=1.5)
        return self.available

    def _run(self) -> None:
        user32 = ctypes.WinDLL("user32", use_last_error=True)
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

        user32.RegisterHotKey.argtypes = [w.HWND, ctypes.c_int, w.UINT, w.UINT]
        user32.RegisterHotKey.restype = w.BOOL
        user32.UnregisterHotKey.argtypes = [w.HWND, ctypes.c_int]
        user32.GetMessageW.argtypes = [ctypes.POINTER(w.MSG), w.HWND, w.UINT, w.UINT]
        user32.GetMessageW.restype = w.BOOL
        kernel32.GetCurrentThreadId.restype = w.DWORD

        self._thread_id = kernel32.GetCurrentThreadId()

        chosen = None
        for label, modifiers, up_vk, down_vk in CANDIDATES:
            flags = modifiers | MOD_NOREPEAT
            if user32.RegisterHotKey(None, _HOTKEY_UP, flags, up_vk):
                if user32.RegisterHotKey(None, _HOTKEY_DOWN, flags, down_vk):
                    chosen = (label, up_vk, down_vk)
                    break
                user32.UnregisterHotKey(None, _HOTKEY_UP)
        if chosen is None:
            self.available = False
            return

        self._registered = chosen
        self.label = chosen[0]
        self.available = True

        message = w.MSG()
        while user32.GetMessageW(byref(message), None, 0, 0) > 0:
            if message.message == WM_HOTKEY:
                if message.wParam == _HOTKEY_UP:
                    self.events.put("up")
                elif message.wParam == _HOTKEY_DOWN:
                    self.events.put("down")
        user32.UnregisterHotKey(None, _HOTKEY_UP)
        user32.UnregisterHotKey(None, _HOTKEY_DOWN)

    def stop(self) -> None:
        if not self._running:
            return
        self._running = False
        if self._thread_id:
            user32 = ctypes.WinDLL("user32", use_last_error=True)
            user32.PostThreadMessageW.argtypes = [w.DWORD, w.UINT, w.WPARAM, w.LPARAM]
            user32.PostThreadMessageW(self._thread_id, WM_QUIT, 0, 0)
