"""Taskbar notification-area icon (Shell_NotifyIcon) for Luma.

The icon lives on its own thread with a real Win32 message pump; clicks are
turned into plain strings and pushed back to the Tk thread through a queue.
"""

from __future__ import annotations

import ctypes
import os
import threading
import time
from ctypes import byref
from ctypes import wintypes as w
from pathlib import Path

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_shell32 = ctypes.WinDLL("shell32", use_last_error=True)
_kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

WM_APP = 0x8000
WM_TRAYICON = WM_APP + 1
WM_CLOSE = 0x0010
WM_DESTROY = 0x0002
WM_COMMAND = 0x0111

WM_LBUTTONUP = 0x0202
WM_RBUTTONUP = 0x0205
WM_LBUTTONDBLCLK = 0x0203
WM_CONTEXTMENU = 0x007B

NIM_ADD = 0x00000000
NIM_MODIFY = 0x00000001
NIM_DELETE = 0x00000002
NIM_SETVERSION = 0x00000004

# NOTIFYICON_VERSION_4: the shell reports clicks through wParam instead of
# lParam, and Windows 11 uses it for icons living in the overflow flyout.
NOTIFYICON_VERSION_4 = 4
_ICON_UID = int(os.environ.get("LUMA_TRAY_UID", "19541"))  # 0x4C55, unique per icon
NIN_SELECT = 0x0400
NIN_KEYSELECT = 0x0401
NIF_MESSAGE = 0x00000001
NIF_ICON = 0x00000002
NIF_TIP = 0x00000004
NIF_INFO = 0x00000010

IMAGE_ICON = 1
LR_LOADFROMFILE = 0x00000010
LR_DEFAULTSIZE = 0x00000040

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


class _NOTIFYICONDATAW(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD),
        ("hWnd", w.HWND),
        ("uID", w.UINT),
        ("uFlags", w.UINT),
        ("uCallbackMessage", w.UINT),
        ("hIcon", w.HANDLE),
        ("szTip", w.WCHAR * 128),
        ("dwState", w.DWORD),
        ("dwStateMask", w.DWORD),
        ("szInfo", w.WCHAR * 256),
        ("uVersion", w.UINT),
        ("szInfoTitle", w.WCHAR * 64),
        ("dwInfoFlags", w.DWORD),
        ("guidItem", ctypes.c_byte * 16),
        ("hBalloonIcon", w.HANDLE),
    ]


_user32.CreateWindowExW.restype = w.HWND
_user32.CreateWindowExW.argtypes = [
    w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD, ctypes.c_int, ctypes.c_int,
    ctypes.c_int, ctypes.c_int, w.HWND, w.HMENU, w.HINSTANCE, w.LPVOID,
]
_user32.DefWindowProcW.restype = _LRESULT
_user32.DefWindowProcW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
_user32.RegisterClassW.argtypes = [ctypes.POINTER(_WNDCLASSW)]
_user32.RegisterClassW.restype = w.WORD
_user32.GetMessageW.argtypes = [ctypes.POINTER(_MSG), w.HWND, w.UINT, w.UINT]
_user32.TranslateMessage.argtypes = [ctypes.POINTER(_MSG)]
_user32.DispatchMessageW.argtypes = [ctypes.POINTER(_MSG)]
_user32.PostMessageW.argtypes = [w.HWND, w.UINT, w.WPARAM, w.LPARAM]
_user32.DestroyWindow.argtypes = [w.HWND]
_user32.LoadImageW.restype = w.HANDLE
_user32.LoadImageW.argtypes = [w.HINSTANCE, w.LPCWSTR, w.UINT,
                               ctypes.c_int, ctypes.c_int, w.UINT]
_user32.DestroyIcon.argtypes = [w.HANDLE]
_user32.SetForegroundWindow.argtypes = [w.HWND]

_user32.LoadIconW.restype = w.HANDLE
_user32.LoadIconW.argtypes = [w.HINSTANCE, w.LPCWSTR]
_user32.GetCursorPos.argtypes = [ctypes.POINTER(w.POINT)]
_user32.PostThreadMessageW.argtypes = [w.DWORD, w.UINT, w.WPARAM, w.LPARAM]
_kernel32.GetCurrentThreadId.restype = w.DWORD

_shell32.Shell_NotifyIconW.argtypes = [w.DWORD, ctypes.POINTER(_NOTIFYICONDATAW)]
_shell32.Shell_NotifyIconW.restype = w.BOOL

_kernel32.GetModuleHandleW.argtypes = [w.LPCWSTR]
_kernel32.GetModuleHandleW.restype = w.HMODULE

_user32.RegisterWindowMessageW.argtypes = [w.LPCWSTR]
_user32.RegisterWindowMessageW.restype = w.UINT
# Broadcast when Explorer (re)starts; the icon has to be added again.
_TASKBAR_CREATED = _user32.RegisterWindowMessageW("TaskbarCreated")

_user32.SetTimer.argtypes = [w.HWND, ctypes.c_size_t, w.UINT, ctypes.c_void_p]
_user32.SetTimer.restype = ctypes.c_size_t
_user32.KillTimer.argtypes = [w.HWND, ctypes.c_size_t]
WM_TIMER = 0x0113
_READD_TIMER = 1
_WATCH_TIMER = 2

_CLASS_NAME = "LumaTrayHost"
_class_registered = False
_class_lock = threading.Lock()
_wndproc_ref = None

# --- low-level mouse hook: lets the flyout close when the user clicks away ---
WH_MOUSE_LL = 14
WM_LBUTTONDOWN = 0x0201
WM_RBUTTONDOWN = 0x0204
WM_MBUTTONDOWN = 0x0207
_HOOKPROC = ctypes.WINFUNCTYPE(_LRESULT, ctypes.c_int, w.WPARAM, w.LPARAM)


class _MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [("pt", w.POINT), ("mouseData", w.DWORD), ("flags", w.DWORD),
                ("time", w.DWORD), ("dwExtraInfo", ctypes.c_size_t)]


class _NOTIFYICONIDENTIFIER(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("hWnd", w.HWND), ("uID", w.UINT),
                ("guidItem", ctypes.c_byte * 16)]


_user32.SetWindowsHookExW.restype = w.HANDLE
_user32.SetWindowsHookExW.argtypes = [ctypes.c_int, _HOOKPROC, w.HINSTANCE, w.DWORD]
_user32.UnhookWindowsHookEx.argtypes = [w.HANDLE]
_user32.CallNextHookEx.restype = _LRESULT
_user32.CallNextHookEx.argtypes = [w.HANDLE, ctypes.c_int, w.WPARAM, w.LPARAM]
_shell32.Shell_NotifyIconGetRect.argtypes = [ctypes.POINTER(_NOTIFYICONIDENTIFIER),
                                             ctypes.POINTER(w.RECT)]
_shell32.Shell_NotifyIconGetRect.restype = ctypes.c_long

# --- overflow flyout hit test -------------------------------------------------
# Windows 11 keeps icons we add inside the "show hidden icons" flyout.  The
# shell sometimes registers such an icon but never posts the click message
# back, so the icon looks dead.  We therefore recognise clicks on our own icon
# ourselves: the flyout window class below exists only while the panel is
# open, and Shell_NotifyIconGetRect then reports the cell the icon occupies.
_OVERFLOW_CLASS = "TopLevelWindowForOverflowXamlIsland"


class _MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", w.DWORD), ("rcMonitor", w.RECT),
                ("rcWork", w.RECT), ("dwFlags", w.DWORD)]


_user32.FindWindowW.argtypes = [w.LPCWSTR, w.LPCWSTR]
_user32.FindWindowW.restype = w.HWND
_user32.MonitorFromPoint.argtypes = [w.POINT, w.DWORD]
_user32.MonitorFromPoint.restype = w.HANDLE
_user32.GetMonitorInfoW.argtypes = [w.HANDLE, ctypes.POINTER(_MONITORINFO)]
_user32.GetMonitorInfoW.restype = w.BOOL


def _debug(msg: str) -> None:  # pragma: no cover - only used while diagnosing
    if not os.environ.get("LUMA_TRAY_DEBUG"):
        return
    try:
        with open(os.path.join(os.environ.get("TEMP", "."), "luma_tray.log"),
                  "a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%H:%M:%S')} {msg}\n")
    except Exception:
        pass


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
        wc.lpszClassName = _CLASS_NAME
        if not _user32.RegisterClassW(byref(wc)):
            error = ctypes.get_last_error()
            if error not in (0, 1410):
                raise OSError(error, "RegisterClassW failed")
        _class_registered = True


class TrayIcon:
    """Notification-area icon with a callback queue."""

    def __init__(self, icon_path: Path | str | None, tooltip: str = "Luma",
                 dispatch=None, on_click=None) -> None:
        self._icon_path = str(icon_path) if icon_path else ""
        self._tooltip = tooltip
        self._dispatch = dispatch or (lambda _event: None)
        self._on_click = on_click
        self._hwnd = None
        self._hicon = None
        self._ready = threading.Event()
        self._thread: threading.Thread | None = None
        self._data = None
        self._readd_left = 0
        self._visible = False
        self._thread_id = 0
        self._hook = None
        self._hook_ref = None
        self._tray_rect = (0, 0, 0, 0)
        self._flyout_rect: tuple[int, int, int, int] | None = None
        self._stop = threading.Event()

    # ------------------------------------------------------------------
    @property
    def hwnd(self):
        return self._hwnd

    def start(self) -> bool:
        if self._thread is not None:
            return self._visible
        self._thread = threading.Thread(target=self._run, name="LumaTray", daemon=True)
        self._thread.start()
        self._ready.wait(2.0)
        return self._visible

    def _load_icon(self):
        if not self._icon_path or not os.path.exists(self._icon_path):
            return _user32.LoadIconW(None, ctypes.c_wchar_p(32512))  # IDI_APPLICATION
        return _user32.LoadImageW(None, self._icon_path, IMAGE_ICON, 0, 0,
                                  LR_LOADFROMFILE | LR_DEFAULTSIZE)

    def _run(self) -> None:
        self._thread_id = _kernel32.GetCurrentThreadId()
        try:
            _ensure_class()
            self._hwnd = _user32.CreateWindowExW(
                0, _CLASS_NAME, "Luma tray", 0, 0, 0, 0, 0,
                None, None, _kernel32.GetModuleHandleW(None), None,
            )
            if not self._hwnd:
                return
            self._hicon = self._load_icon()
            if not self._add_icon():
                return
            self._install_hook()
            if self._on_click is not None:
                threading.Thread(target=self._watch_rect, name="LumaFlyoutWatch",
                                 daemon=True).start()
            # The shell can drop our icon (Explorer restart, crash, theme switch).
            # Watch it and put it back; otherwise the app silently loses its tray.
            _user32.SetTimer(self._hwnd, _WATCH_TIMER, 3000, None)
        except Exception:
            self._visible = False
        finally:
            self._ready.set()

        if not self._visible:
            return
        msg = _MSG()
        while _user32.GetMessageW(byref(msg), None, 0, 0) > 0:
            if msg.message == WM_TRAYICON:
                # Version 4 carries the notification code in wParam, legacy
                # shells put the mouse message in the low word of lParam.
                code = msg.wParam & 0xFFFF
                legacy = msg.lParam & 0xFFFF
                _debug(f"trayicon wparam={code:#x} lparam={legacy:#x}")
                if code in (NIN_SELECT, NIN_KEYSELECT) or legacy == WM_LBUTTONUP:
                    self._dispatch("left")
                elif code == WM_CONTEXTMENU or legacy == WM_RBUTTONUP:
                    self._dispatch("right")
                elif legacy == WM_LBUTTONDBLCLK:
                    self._dispatch("double")
                continue
            if msg.message == _TASKBAR_CREATED:
                # Explorer restarted: the shell dropped every icon, re-add ours.
                # The new shell may not be ready for a moment, so retry on a timer.
                self._visible = False
                self._readd_left = 20
                _user32.SetTimer(self._hwnd, _READD_TIMER, 500, None)
                continue
            if msg.message == WM_TIMER and msg.wParam == _READD_TIMER:
                if self._add_icon() or self._readd_left <= 0:
                    _user32.KillTimer(self._hwnd, _READD_TIMER)
                else:
                    self._readd_left -= 1
                continue
            if msg.message == WM_TIMER and msg.wParam == _WATCH_TIMER:
                if not self._icon_present():
                    self._add_icon()
                continue
            _user32.TranslateMessage(byref(msg))
            _user32.DispatchMessageW(byref(msg))

    # ------------------------------------------------------------------
    def _ident(self) -> "_NOTIFYICONIDENTIFIER":
        ident = _NOTIFYICONIDENTIFIER()
        ident.cbSize = ctypes.sizeof(ident)
        ident.hWnd = self._hwnd
        ident.uID = _ICON_UID
        return ident

    def _icon_present(self) -> bool:
        try:
            rect = w.RECT()
            return _shell32.Shell_NotifyIconGetRect(byref(self._ident()),
                                                    byref(rect)) == 0
        except Exception:
            return True

    def _add_icon(self) -> bool:
        data = _NOTIFYICONDATAW()
        data.cbSize = ctypes.sizeof(data)
        data.hWnd = self._hwnd
        data.uID = _ICON_UID
        data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        data.uCallbackMessage = WM_TRAYICON
        data.hIcon = self._hicon
        data.szTip = self._tooltip[:127]
        if not _shell32.Shell_NotifyIconW(NIM_ADD, byref(data)):
            _debug(f"add failed err={ctypes.get_last_error()}")
            self._visible = False
            return False
        _debug("add ok")
        data.uVersion = NOTIFYICON_VERSION_4
        _shell32.Shell_NotifyIconW(NIM_SETVERSION, byref(data))
        self._data = data
        self._visible = True
        self._read_rect()
        return True

    def _read_rect(self) -> None:
        """Where the shell actually put the icon (it may live in the overflow)."""

        try:
            ident = _NOTIFYICONIDENTIFIER()
            ident.cbSize = ctypes.sizeof(ident)
            ident.hWnd = self._hwnd
            ident.uID = _ICON_UID
            rect = w.RECT()
            if _shell32.Shell_NotifyIconGetRect(byref(ident), byref(rect)) == 0:
                self._tray_rect = (rect.left, rect.top, rect.right, rect.bottom)
        except Exception:
            pass

    def _install_hook(self) -> None:
        if self._on_click is None or os.environ.get("LUMA_NO_HOOK"):
            _debug("hook skipped")
            return
        try:
            self._hook_ref = _HOOKPROC(self._mouse_proc)
            self._hook = _user32.SetWindowsHookExW(
                WH_MOUSE_LL, self._hook_ref, _kernel32.GetModuleHandleW(None), 0)
            _debug(f"hook={'ok' if self._hook else 'fail err=' + str(ctypes.get_last_error())}")
        except Exception as exc:
            self._hook = None
            _debug(f"hook error {exc!r}")

    def _mouse_proc(self, code, wparam, lparam):  # pragma: no cover - Win32 callback
        try:
            if code >= 0 and wparam in (WM_LBUTTONDOWN, WM_RBUTTONDOWN, WM_MBUTTONDOWN):
                info = ctypes.cast(lparam, ctypes.POINTER(_MSLLHOOKSTRUCT)).contents
                x, y = info.pt.x, info.pt.y
                if wparam in (WM_LBUTTONDOWN, WM_RBUTTONDOWN) and self._hit_icon(x, y):
                    # The shell does not always forward clicks for icons living
                    # in the overflow flyout, so act on the click here and stop
                    # it from reaching the shell (no duplicate menu).
                    self._dispatch("left" if wparam == WM_LBUTTONDOWN else "right")
                    return 1
                if self._on_click is not None:
                    self._on_click(x, y)
        except Exception:
            pass
        return _user32.CallNextHookEx(None, code, wparam, lparam)

    def _fresh_rect(self) -> tuple[int, int, int, int] | None:
        """The icon cell reported by the shell, or None when it is unusable.

        A hidden icon reports the chevron cell on the taskbar, and the shell can
        lag a frame behind right after the flyout opens, so anything whose
        bottom edge sits in the taskbar is rejected here.
        """

        try:
            rect = w.RECT()
            if _shell32.Shell_NotifyIconGetRect(byref(self._ident()), byref(rect)) != 0:
                return None
            if rect.right <= rect.left or rect.bottom <= rect.top:
                return None
            mi = _MONITORINFO()
            mi.cbSize = ctypes.sizeof(mi)
            point = w.POINT(rect.left + 2, rect.top + 2)
            mon = _user32.MonitorFromPoint(point, 2)  # nearest
            if not _user32.GetMonitorInfoW(mon, byref(mi)):
                return None
            if rect.bottom > mi.rcWork.bottom:
                return None
            return (rect.left, rect.top, rect.right, rect.bottom)
        except Exception:
            return None

    def _watch_rect(self) -> None:
        """Track the icon cell while the overflow flyout is on screen."""

        while not self._stop.wait(0.15):
            try:
                if not _user32.FindWindowW(_OVERFLOW_CLASS, None):
                    self._flyout_rect = None
                    continue
                fresh = self._fresh_rect()
                if fresh:
                    self._flyout_rect = fresh
            except Exception:
                pass

    def _hit_icon(self, x: int, y: int) -> bool:
        """True when (x, y) lands on our own icon inside the overflow flyout."""

        if not self._hwnd or not self._visible:
            return False
        if not _user32.FindWindowW(_OVERFLOW_CLASS, None):
            self._flyout_rect = None
            return False
        rect = self._fresh_rect() or self._flyout_rect
        if not rect:
            return False
        self._flyout_rect = rect
        left, top, right, bottom = rect
        ok = left <= x < right and top <= y < bottom
        _debug(f"hit pt=({x},{y}) rect={rect} ok={ok}")
        return ok

    def tray_rect(self) -> tuple[int, int, int, int]:
        return self._tray_rect

    # ------------------------------------------------------------------
    def set_tooltip(self, text: str) -> None:
        if not self._data or not self._hwnd:
            return
        self._tooltip = text
        self._data.szTip = text[:127]
        self._data.uFlags = NIF_TIP
        try:
            _shell32.Shell_NotifyIconW(NIM_MODIFY, byref(self._data))
        except Exception:
            pass

    def notify(self, title: str, text: str) -> None:
        """Show a balloon from the icon (used once to explain the overflow area)."""

        if not self._data or not self._hwnd:
            return
        try:
            self._data.uFlags = NIF_INFO
            self._data.szInfoTitle = title[:63]
            self._data.szInfo = text[:255]
            self._data.dwInfoFlags = 0x00000001  # NIIF_INFO
            _shell32.Shell_NotifyIconW(NIM_MODIFY, byref(self._data))
            self._data.uFlags = NIF_MESSAGE | NIF_ICON | NIF_TIP
        except Exception:
            pass

    def cursor_pos(self) -> tuple[int, int]:
        point = w.POINT()
        try:
            _user32.GetCursorPos(byref(point))
        except Exception:
            return (0, 0)
        return (point.x, point.y)

    def stop(self) -> None:
        self._stop.set()
        if self._hook:
            try:
                _user32.UnhookWindowsHookEx(self._hook)
            except Exception:
                pass
            self._hook = None
        if not self._visible or not self._data:
            return
        try:
            _shell32.Shell_NotifyIconW(NIM_DELETE, byref(self._data))
        except Exception:
            pass
        self._visible = False
        if self._thread_id:
            try:
                _user32.PostThreadMessageW(self._thread_id, 0x0012, 0, 0)  # WM_QUIT
            except Exception:
                pass
        if self._hicon:
            try:
                _user32.DestroyIcon(self._hicon)
            except Exception:
                pass

