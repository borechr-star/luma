"""Gamma ramp dimming - the last-resort software fallback.

Works on every Windows machine (no drivers, no DDC support required), but it
changes the pixel values instead of the backlight, so contrast drops a bit.
"""

from __future__ import annotations

import ctypes
from ctypes import byref
from ctypes import wintypes as w

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

_user32.GetDC.argtypes = [w.HWND]
_user32.GetDC.restype = w.HDC
_user32.ReleaseDC.argtypes = [w.HWND, w.HDC]

_gdi32.GetDeviceGammaRamp.argtypes = [w.HDC, ctypes.c_void_p]
_gdi32.SetDeviceGammaRamp.argtypes = [w.HDC, ctypes.c_void_p]

_Ramp = w.WORD * 256


def _build_ramp(percent: int) -> tuple:
    """Exponent curve: 100% is linear, lower values sink the mid-tones."""
    scale = max(15, min(100, int(percent))) / 100.0
    gamma = 1.0 + (1.0 - scale) * 2.2
    table = []
    for step in range(256):
        norm = step / 255.0
        table.append(int(round((norm ** gamma) * 65535)))
    return tuple(table)


class GammaDimmer:
    """Software dimming applied to the primary display."""

    method = "软件调光"

    def __init__(self):
        self._hdc = _user32.GetDC(None)
        self._percent = 100
        original = (_Ramp * 3)()
        self._has_original = bool(_gdi32.GetDeviceGammaRamp(self._hdc, byref(original)))
        self._original = original

    @property
    def supported(self) -> bool:
        return bool(self._hdc)

    def get_percent(self) -> int:
        return self._percent

    def set_percent(self, value: int) -> bool:
        value = max(0, min(100, int(value)))
        table = _build_ramp(value)
        ramp = (_Ramp * 3)()
        for channel in range(3):
            for step in range(256):
                ramp[channel][step] = table[step]
        ok = bool(_gdi32.SetDeviceGammaRamp(self._hdc, byref(ramp)))
        if ok:
            self._percent = value
        return ok

    def reset(self) -> None:
        if self._has_original and self._hdc:
            try:
                _gdi32.SetDeviceGammaRamp(self._hdc, byref(self._original))
            except Exception:
                pass
        self._percent = 100

    def close(self) -> None:
        self.reset()
        if self._hdc:
            try:
                _user32.ReleaseDC(None, self._hdc)
            except Exception:
                pass
            self._hdc = None
