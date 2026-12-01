"""Gamma-ramp dimming, applied per monitor.

The ramp lives in the display pipe, so every pixel the desktop composes goes
through it: normal windows, full-screen video *and* DWM layers such as taskbar
thumbnails. That makes it a much better software channel than a black overlay
window, which the DWM preview layer draws on top of.

The cleanest ramp Windows had before Luma touched it is persisted under
``%APPDATA%\\Luma\\gamma_base.json``. That serves two purposes: ICC calibration
survives, and a ramp left behind by a crashed / force-killed run is repaired the
next time Luma starts.
"""

from __future__ import annotations

import atexit
import base64
import ctypes
import json
import os
import threading
from ctypes import byref
from ctypes import wintypes as w
from pathlib import Path

from .. import single

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

_user32.GetDC.argtypes = [w.HWND]
_user32.GetDC.restype = w.HDC
_user32.ReleaseDC.argtypes = [w.HWND, w.HDC]
_gdi32.CreateDCW.restype = w.HDC
_gdi32.CreateDCW.argtypes = [w.LPCWSTR, w.LPCWSTR, w.LPCWSTR, ctypes.c_void_p]
_gdi32.DeleteDC.argtypes = [w.HDC]
_gdi32.GetDeviceGammaRamp.argtypes = [w.HDC, ctypes.c_void_p]
_gdi32.SetDeviceGammaRamp.argtypes = [w.HDC, ctypes.c_void_p]

_Ramp = w.WORD * 256

# 0 % still leaves a sliver of light so the user can find the app again.
_FLOOR = 0.04

_restore_at_exit: list = []
_watchdog_started = False
_watchdog_lock = threading.Lock()


class _RampSet(ctypes.Structure):
    _fields_ = [("red", _Ramp), ("green", _Ramp), ("blue", _Ramp)]


def _open_dc(device: str | None) -> int:
    """HDC for one display, or the whole desktop when device is None."""

    if device:
        handle = _gdi32.CreateDCW("DISPLAY", device, None, None)
        if handle:
            return handle
    return _user32.GetDC(None)


def _is_real_dc(handle: int) -> bool:
    return bool(handle) and handle not in (0, -1)


# -- persistence ---------------------------------------------------------
def _store_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "Luma" / "gamma_base.json"


def _key_of(device: str | None) -> str:
    return (device or "primary").upper()


def _load_saved(device: str | None) -> _RampSet | None:
    try:
        raw = json.loads(_store_path().read_text(encoding="utf-8"))
        payload = raw.get(_key_of(device))
        if not payload:
            return None
        blob = base64.b64decode(payload)
        if len(blob) != ctypes.sizeof(_RampSet):
            return None
        ramp = _RampSet()
        ctypes.memmove(byref(ramp), blob, len(blob))
        return ramp
    except Exception:
        return None


def _save_base(device: str | None, ramp: _RampSet) -> None:
    try:
        path = _store_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        data = {}
        if path.exists():
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        blob = ctypes.string_at(byref(ramp), ctypes.sizeof(_RampSet))
        data[_key_of(device)] = base64.b64encode(blob).decode("ascii")
        path.write_text(json.dumps(data, indent=2), encoding="utf-8")
    except Exception:
        pass


def _same_ramp(left: _RampSet, right: _RampSet) -> bool:
    return (ctypes.string_at(byref(left), ctypes.sizeof(_RampSet))
            == ctypes.string_at(byref(right), ctypes.sizeof(_RampSet)))


class GammaDimmer:
    """Per-monitor dimming through the display's gamma table."""

    method = "软件调光"
    detail = "Gamma 曲线 · 兼容模式"

    def __init__(self, device: str | None = None) -> None:
        self._device = device
        self._percent = 100
        self._closed = False
        self._lock = threading.Lock()
        self._hdc = _open_dc(device)
        self._owned_dc = bool(device and _is_real_dc(self._hdc))

        current: _RampSet | None = None
        if _is_real_dc(self._hdc):
            probe = _RampSet()
            if _gdi32.GetDeviceGammaRamp(self._hdc, byref(probe)):
                current = probe

        saved = _load_saved(device)
        if current is None:
            self._original = saved
        elif saved is None:
            self._original = current
            _save_base(device, current)
        else:
            # A crashed run may have left a dimmed ramp behind: put the clean
            # one back before anyone (including this process) trusts it.
            if not single.in_use() and not _same_ramp(current, saved):
                try:
                    _gdi32.SetDeviceGammaRamp(self._hdc, byref(saved))
                except Exception:
                    pass
            self._original = saved

        if self._original is not None:
            _restore_at_exit.append(self)
        self._start_watchdog()

    # -- capability ----------------------------------------------------
    @property
    def supported(self) -> bool:
        return self._original is not None and _is_real_dc(self._hdc)

    # -- ramp maths ----------------------------------------------------
    def _scale_ramp(self, percent: int) -> _RampSet | None:
        if self._original is None:
            return None
        scale = _FLOOR + (1.0 - _FLOOR) * (max(0, min(100, int(percent))) / 100.0)
        ramp = _RampSet()
        for channel in ("red", "green", "blue"):
            source = getattr(self._original, channel)
            target = getattr(ramp, channel)
            for step in range(256):
                target[step] = int(source[step] * scale) & 0xFFFF
        return ramp

    def _curve_ramp(self, percent: int) -> _RampSet:
        """Exponent curve: white stays at full scale, mid-tones sink.

        Some drivers reject a ramp whose maximum is far below 65535, which is
        exactly what a scale ramp does at low brightness - this is the retry.
        """

        value = max(0, min(100, int(percent)))
        gamma = 1.0 + (1.0 - value / 100.0) * 3.2
        ramp = _RampSet()
        for channel in ("red", "green", "blue"):
            target = getattr(ramp, channel)
            for step in range(256):
                target[step] = int(((step / 255.0) ** gamma) * 65535)
        return ramp

    def _put(self, ramp: _RampSet) -> bool:
        if not _is_real_dc(self._hdc):
            return False
        with self._lock:
            if self._closed:
                return False
            return bool(_gdi32.SetDeviceGammaRamp(self._hdc, byref(ramp)))

    def _apply(self, percent: int) -> bool:
        scale = self._scale_ramp(percent)
        if scale is not None and self._put(scale):
            return True
        return self._put(self._curve_ramp(percent))

    # -- public API ----------------------------------------------------
    def get_percent(self) -> int:
        return self._percent

    def set_percent(self, value: int) -> bool:
        value = max(0, min(100, int(value)))
        if not self._apply(value):
            return False
        self._percent = value
        return True

    def reapply(self) -> None:
        """Drivers / full-screen switches sometimes drop our ramp."""

        if 0 <= self._percent < 100:
            self._apply(self._percent)

    def reset(self) -> None:
        if self._original is not None:
            self._put(self._original)
        self._percent = 100

    def close(self) -> None:
        self.reset()
        with self._lock:
            if self._closed:
                return
            self._closed = True
            if _is_real_dc(self._hdc):
                try:
                    if self._owned_dc:
                        _gdi32.DeleteDC(self._hdc)
                    else:
                        _user32.ReleaseDC(None, self._hdc)
                except Exception:
                    pass
            self._hdc = 0

    # -- keep alive ----------------------------------------------------
    def _start_watchdog(self) -> None:
        global _watchdog_started
        with _watchdog_lock:
            if _watchdog_started:
                return
            _watchdog_started = True

        def loop() -> None:
            while True:
                threading.Event().wait(4.0)
                for dimmer in list(_restore_at_exit):
                    try:
                        dimmer.reapply()
                    except Exception:
                        pass

        threading.Thread(target=loop, name="LumaGammaWatchdog", daemon=True).start()


def restore_saved_ramps() -> int:
    """Put every stored clean ramp back; returns how many monitors were fixed."""

    fixed = 0
    try:
        data = json.loads(_store_path().read_text(encoding="utf-8"))
    except Exception:
        return 0
    for key in list(data):
        if key == "PRIMARY":
            continue
        hdc = _open_dc(key)
        ramp = _load_saved(key)
        if ramp is not None and _is_real_dc(hdc):
            if _gdi32.SetDeviceGammaRamp(hdc, byref(ramp)):
                fixed += 1
        if _is_real_dc(hdc):
            try:
                _gdi32.DeleteDC(hdc)
            except Exception:
                pass
    return fixed


def _emergency_restore() -> None:
    for dimmer in list(_restore_at_exit):
        try:
            dimmer.reset()
        except Exception:
            pass


atexit.register(_emergency_restore)
