"""Software dimming with a click-through black overlay.

Every panel gets one borderless, mouse-transparent, always-on-top window whose
alpha tracks the requested brightness. Unlike the gamma ramp this keeps colours
intact - it is the closest software approximation of a lower backlight, and it
works on monitors that speak no DDC at all.
"""

from __future__ import annotations

import ctypes
import threading
from ctypes import byref
from ctypes import wintypes as w

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WS_EX_LAYERED = 0x00080000
WS_EX_TRANSPARENT = 0x00000020
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000

WS_POPUP = 0x80000000
GWL_EXSTYLE = -20
LWA_ALPHA = 0x00000002
HWND_TOPMOST = -1
SWP_NOACTIVATE = 0x0010
SWP_SHOWWINDOW = 0x0040

# 100 % brightness -> invisible, 0 % -> this much black on top of the desktop.
MAX_ALPHA = 205

_LRESULT = ctypes.c_ssize_t
_WNDPROC = ctypes.WINFUNCTYPE(_LRESULT, w.HWND, w.UINT, w.WPARAM, w.LPARAM)


class _WNDCLASSW(ctypes.Structure):
    _fields_ = [
        ("style", w.UINT),
        ("lpfnWndProc", _WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", w.HINSTANCE),
        ("hIcon", w.HANDLE),
        ("hCursor", w.HANDLE),
        ("hbrBackground", w.HBRUSH),
        ("lpszMenuName", w.LPCWSTR),
        ("lpszClassName", w.LPCWSTR),
    ]


class _MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", w.HWND),
        ("message", w.UINT),
        ("wParam", w.WPARAM),
        ("lParam", w.LPARAM),
        ("time", w.DWORD),
        ("pt", w.POINT),
    ]


_user32.CreateWindowExW.restype = w.HWND
_user32.CreateWindowExW.argtypes = [
    w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID,
]
_user32.SetLayeredWindowAttributes.argtypes = [w.HWND, w.DWORD, ctypes.c_ubyte, w.DWORD]
_user32.SetWindowPos.argtypes = [
    w.HWND, w.HWND, ctypes.c_int, ctypes.c_int, ctypes.c_int, ctypes.c_int, w.UINT
]
_user32.ShowWindow.argtypes = [w.HWND, ctypes.c_int]
_user32.DestroyWindow.argtypes = [w.HWND]
_user32.DefWindowProcW.restype = _LRESULT
_user32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
_user32.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASSW)]
_user32.RegisterClassW.restype = w.WORD
_user32.GetMessageW.argtypes = [ctypes.POINTER(_MSG), w.HWND, w.UINT, w.UINT]
_user32.GetMessageW.restype = ctypes.c_int
_user32.TranslateMessage.argtypes = [ctypes.POINTER(_MSG)]
_user32.DispatchMessageW.argtypes = [ctypes.POINTER(_MSG)]
_user32.DispatchMessageW.restype = _LRESULT
_user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]

_kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
_kernel32.GetModuleHandleW.restype = w.HMODULE

_gdi32.CreateSolidBrush.argtypes = [w.COLORREF]
_gdi32.CreateSolidBrush.restype = w.HBRUSH

_CLASS_NAME = "LumaOverlayWindow"
_class_registered = False
_class_lock = threading.Lock()
_wndproc_ref = None


def _wndproc(hwnd, message, wparam, lparam):  # pragma: no cover - Win32 callback
    return _user32.DefWindowProcW(hwnd, message, wparam, lparam)


def _ensure_class() -> None:
    global _class_registered, _wndproc_ref
    with _class_lock:
        if _class_registered:
            return
        _wndproc_ref = _WNDPROC(_wndproc)
        wc = _WNDCLASSW()
        wc.lpfnWndProc = _wndproc_ref
        wc.hInstance = _kernel32.GetModuleHandleW(None)
        wc.hbrBackground = _gdi32.CreateSolidBrush(0x000000)
        wc.lpszClassName = _CLASS_NAME
        if not _user32.RegisterClassW(byref(wc)):
            error = ctypes.get_last_error()
            # 1410 = class already registered, that is fine.
            if error not in (0, 1410):
                raise OSError(error, "RegisterClassW failed")
        _class_registered = True


class _OverlayWindow:
    """One black window bound to one monitor rectangle."""

    def __init__(self, rect: tuple[int, int, int, int]) -> None:
        self.rect = rect
        self.hwnd = None
        self._ready = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()
        self._ready.wait(1.5)

    def _run(self) -> None:
        try:
            _ensure_class()
            ex_style = (WS_EX_LAYERED | WS_EX_TRANSPARENT | WS_EX_TOOLWINDOW
                        | WS_EX_TOPMOST | WS_EX_NOACTIVATE)
            left, top, right, bottom = self.rect
            self.hwnd = _user32.CreateWindowExW(
                ex_style, _CLASS_NAME, "", WS_POPUP,
                left, top, max(1, right - left), max(1, bottom - top),
                None, None, _kernel32.GetModuleHandleW(None), None,
            )
            if not self.hwnd:
                return
            _user32.SetLayeredWindowAttributes(self.hwnd, 0, 0, LWA_ALPHA)
            _user32.SetWindowPos(self.hwnd, w.HWND(HWND_TOPMOST), left, top,
                                 max(1, right - left), max(1, bottom - top),
                                 SWP_NOACTIVATE | SWP_SHOWWINDOW)
            _user32.ShowWindow(self.hwnd, 4)  # SW_SHOWNOACTIVATE
        except Exception:
            self.hwnd = None
        finally:
            self._ready.set()

        if not self.hwnd:
            return
        msg = _MSG()
        while _user32.GetMessageW(byref(msg), None, 0, 0) > 0:
            _user32.TranslateMessage(byref(msg))
            _user32.DispatchMessageW(byref(msg))

    @property
    def alive(self) -> bool:
        return bool(self.hwnd)

    def set_alpha(self, alpha: int) -> None:
        alpha = max(0, min(255, int(alpha)))
        if self.hwnd:
            _user32.SetLayeredWindowAttributes(self.hwnd, 0, alpha, LWA_ALPHA)

    def close(self) -> None:
        if self.hwnd:
            try:
                _user32.PostMessageW(self.hwnd, 0x0010, 0, 0)  # WM_CLOSE
            except Exception:
                pass


class OverlayDimmer:
    """Software dimmer that paints a translucent black layer.

    The window is created lazily: when the gamma path is available we never
    put a topmost window on the desktop at all.
    """

    method = "软件遮罩"

    def __init__(self, rect: tuple[int, int, int, int] | None = None) -> None:
        self._rect = rect or _primary_rect()
        self._window: _OverlayWindow | None = None
        self._percent = 100

    def _ensure(self) -> _OverlayWindow | None:
        if self._window is None:
            window = _OverlayWindow(self._rect)
            if not window.alive:
                return None
            self._window = window
        return self._window

    @property
    def supported(self) -> bool:
        return self._window.alive if self._window is not None else True

    def _alpha_for(self, percent: int) -> int:
        return int(round((100 - max(0, min(100, percent))) * MAX_ALPHA / 100.0))

    def get_percent(self) -> int:
        return self._percent

    def set_percent(self, value: int) -> bool:
        value = max(0, min(100, int(value)))
        if value >= 100 and self._window is None:
            self._percent = value
            return True
        window = self._ensure()
        if window is None or not window.alive:
            return False
        window.set_alpha(self._alpha_for(value))
        self._percent = value
        return True

    def close(self) -> None:
        try:
            if self._window is not None:
                self._window.close()
        except Exception:
            pass
        self._window = None
        self._percent = 100


def _primary_rect() -> tuple[int, int, int, int]:
    """Screen rectangle of the primary monitor (fallback: 0,0-1920,1080)."""

    class _RECT(ctypes.Structure):
        _fields_ = [("left", w.LONG), ("top", w.LONG), ("right", w.LONG), ("bottom", w.LONG)]

    rect = _RECT()
    _user32.GetSystemMetrics.restype = ctypes.c_int
    width = _user32.GetSystemMetrics(0)
    height = _user32.GetSystemMetrics(1)
    if width and height:
        return (0, 0, int(width), int(height))
    return (0, 0, 1920, 1080)
