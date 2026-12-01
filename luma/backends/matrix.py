"""Dimming through the Magnification API's full-screen colour matrix.

Unlike a layered overlay window, this transform is applied by the compositor to
the finished desktop image, so *everything* is covered: the taskbar, DWM live
thumbnails in taskbar previews, and any window that happens to be above ours.

The effect is process-scoped on purpose - when Luma exits (or crashes) Windows
drops the matrix by itself, so a killed process can never leave the screen dim.
"""

from __future__ import annotations

import ctypes
import threading

from ctypes import byref

try:
    _mag = ctypes.WinDLL("Magnification.dll")
except OSError:  # pragma: no cover - very old Windows
    _mag = None


class _Matrix(ctypes.Structure):
    _fields_ = [("transform", ctypes.c_float * 25)]


if _mag is not None:
    _mag.MagInitialize.restype = ctypes.c_bool
    _mag.MagUninitialize.restype = ctypes.c_bool
    _mag.MagSetFullscreenColorEffect.argtypes = [ctypes.POINTER(_Matrix)]
    _mag.MagSetFullscreenColorEffect.restype = ctypes.c_bool

_lock = threading.Lock()
_users = 0
_initialised = False


def _identity() -> _Matrix:
    matrix = _Matrix()
    for row in range(5):
        for column in range(5):
            matrix.transform[row * 5 + column] = 1.0 if row == column else 0.0
    return matrix


def _scaled(factor: float) -> _Matrix:
    matrix = _identity()
    for channel in range(3):
        matrix.transform[channel * 5 + channel] = factor
    return matrix


class MatrixDimmer:
    """Full-desktop dimming that also darkens DWM thumbnails."""

    method = "软件调光"
    detail = "全屏色彩矩阵 · 兼容模式"

    def __init__(self) -> None:
        global _users, _initialised
        self._percent = 100
        self._closed = False
        self._ready = False
        if _mag is None:
            return
        with _lock:
            if not _initialised:
                try:
                    _initialised = bool(_mag.MagInitialize())
                except Exception:
                    _initialised = False
            if _initialised:
                _users += 1
                self._ready = True

    @property
    def supported(self) -> bool:
        return self._ready

    def get_percent(self) -> int:
        return self._percent

    def _apply(self, percent: int) -> bool:
        if not self._ready or _mag is None:
            return False
        factor = 0.06 + 0.94 * (max(0, min(100, int(percent))) / 100.0)
        matrix = _scaled(factor)
        try:
            return bool(_mag.MagSetFullscreenColorEffect(byref(matrix)))
        except Exception:
            return False

    def set_percent(self, value: int) -> bool:
        value = max(0, min(100, int(value)))
        if not self._apply(value):
            return False
        self._percent = value
        return True

    def reset(self) -> None:
        if self._ready and _mag is not None:
            try:
                _mag.MagSetFullscreenColorEffect(byref(_identity()))
            except Exception:
                pass
        self._percent = 100

    def close(self) -> None:
        global _users, _initialised
        self.reset()
        with _lock:
            if self._closed:
                return
            self._closed = True
            if self._ready:
                self._ready = False
                _users -= 1
                if _users <= 0 and _initialised and _mag is not None:
                    try:
                        _mag.MagUninitialize()
                    except Exception:
                        pass
                    _initialised = False
