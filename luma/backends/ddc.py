"""DDC/CI backend (VESA MCCS) for external monitors.

Uses the High Level Monitor Configuration API shipped with every Windows:
``GetPhysicalMonitorsFromHMONITOR`` + ``Get/SetMonitorBrightness``.
"""

from __future__ import annotations

import ctypes
from ctypes import POINTER, byref
from ctypes import wintypes as w

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dxva2 = ctypes.WinDLL("dxva2", use_last_error=True)

_BRIGHTNESS_MONITOR = 0x00000001


class _PHYSICAL_MONITOR(ctypes.Structure):
    _fields_ = [
        ("hPhysicalMonitor", w.HANDLE),
        ("szPhysicalMonitorDescription", w.WCHAR * 128),
    ]


class _RECT(ctypes.Structure):
    _fields_ = [("left", w.LONG), ("top", w.LONG), ("right", w.LONG), ("bottom", w.LONG)]


_MONITORENUMPROC = ctypes.WINFUNCTYPE(
    w.BOOL, w.HMONITOR, w.HDC, POINTER(_RECT), w.LPARAM
)

_user32.EnumDisplayMonitors.argtypes = [w.HDC, ctypes.c_void_p, _MONITORENUMPROC, w.LPARAM]
_user32.EnumDisplayMonitors.restype = w.BOOL

_dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.argtypes = [w.HMONITOR, POINTER(w.DWORD)]
_dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR.restype = w.BOOL

_dxva2.GetPhysicalMonitorsFromHMONITOR.argtypes = [
    w.HMONITOR, w.DWORD, POINTER(_PHYSICAL_MONITOR)
]
_dxva2.GetPhysicalMonitorsFromHMONITOR.restype = w.BOOL

_dxva2.DestroyPhysicalMonitors.argtypes = [w.DWORD, POINTER(_PHYSICAL_MONITOR)]
_dxva2.DestroyPhysicalMonitors.restype = w.BOOL

_dxva2.GetMonitorCapabilities.argtypes = [
    w.HANDLE, POINTER(w.DWORD), POINTER(w.DWORD)
]
_dxva2.GetMonitorCapabilities.restype = w.BOOL

_dxva2.GetMonitorBrightness.argtypes = [
    w.HANDLE, POINTER(w.DWORD), POINTER(w.DWORD), POINTER(w.DWORD)
]
_dxva2.GetMonitorBrightness.restype = w.BOOL

_dxva2.SetMonitorBrightness.argtypes = [w.HANDLE, w.DWORD]
_dxva2.SetMonitorBrightness.restype = w.BOOL


class DdcMonitor:
    """One physical monitor reached through DDC/CI."""

    method = "DDC/CI"

    def __init__(self, handle, description, rect, owner):
        self._handle = handle
        self.description = description.strip() or "外接显示器"
        self.rect = rect
        self._owner = owner  # keeps the PHYSICAL_MONITOR array alive
        self.minimum = 0
        self.maximum = 100
        self._supported = False
        self._refresh_range()

    # -- internal ---------------------------------------------------
    def _refresh_range(self) -> None:
        caps = w.DWORD()
        color = w.DWORD()
        if _dxva2.GetMonitorCapabilities(self._handle, byref(caps), byref(color)):
            if not caps.value & _BRIGHTNESS_MONITOR:
                return
        low, cur, high = w.DWORD(), w.DWORD(), w.DWORD()
        if _dxva2.GetMonitorBrightness(self._handle, byref(low), byref(cur), byref(high)):
            if high.value > low.value:
                self.minimum = low.value
                self.maximum = high.value
                self._supported = True

    @property
    def supported(self) -> bool:
        return self._supported

    # -- public -----------------------------------------------------
    def get_percent(self) -> int:
        low, cur, high = w.DWORD(), w.DWORD(), w.DWORD()
        if not _dxva2.GetMonitorBrightness(
            self._handle, byref(low), byref(cur), byref(high)
        ):
            return -1
        if high.value <= low.value:
            return -1
        span = high.value - low.value
        return int(round((cur.value - low.value) * 100.0 / span))

    def set_percent(self, value: int) -> bool:
        value = max(0, min(100, int(value)))
        span = self.maximum - self.minimum
        raw = self.minimum + int(round(span * value / 100.0))
        return bool(_dxva2.SetMonitorBrightness(self._handle, raw))

    def close(self) -> None:
        try:
            count = len(self._owner)
            _dxva2.DestroyPhysicalMonitors(count, self._owner)
        except Exception:
            pass


def enumerate_ddc_monitors():
    """Return the DDC/CI capable physical monitors of this machine."""

    found = []

    def _callback(hmon, hdc, lprc, data):
        rect = (lprc.contents.left, lprc.contents.top,
                lprc.contents.right, lprc.contents.bottom)
        found.append((hmon, rect))
        return True

    _user32.EnumDisplayMonitors(None, None, _MONITORENUMPROC(_callback), 0)

    monitors = []
    for hmon, rect in found:
        count = w.DWORD()
        if not _dxva2.GetNumberOfPhysicalMonitorsFromHMONITOR(hmon, byref(count)):
            continue
        if count.value == 0:
            continue
        array = (_PHYSICAL_MONITOR * count.value)()
        if not _dxva2.GetPhysicalMonitorsFromHMONITOR(hmon, count.value, array):
            continue
        usable = False
        for index in range(count.value):
            entry = array[index]
            monitor = DdcMonitor(entry.hPhysicalMonitor, entry.szPhysicalMonitorDescription,
                                 rect, array)
            if monitor.supported:
                monitors.append(monitor)
                usable = True
        if not usable:
            try:
                _dxva2.DestroyPhysicalMonitors(count.value, array)
            except Exception:
                pass
    return monitors
