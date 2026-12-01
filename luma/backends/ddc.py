"""DDC/CI backend (VESA MCCS) for external monitors.

Three write channels are tried, cheapest first:

* ``vcp10`` - low level ``SetVCPFeature`` with MCCS code 0x10 (brightness)
* ``vcp6b`` - low level ``SetVCPFeature`` with MCCS code 0x6B (backlight)
* ``hl``    - the High Level Monitor Configuration API (``SetMonitorBrightness``)

A monitor that never answers ``GetMonitorCapabilities`` can still accept a
blind write, so ``force=True`` keeps the handle around and writes anyway,
verifying with a read-back when the monitor supports reading.
"""

from __future__ import annotations

import ctypes
from ctypes import POINTER, byref
from ctypes import wintypes as w

_user32 = ctypes.WinDLL("user32", use_last_error=True)
_dxva2 = ctypes.WinDLL("dxva2", use_last_error=True)

_BRIGHTNESS_MONITOR = 0x00000001

VCP_BRIGHTNESS = 0x10
VCP_BACKLIGHT = 0x6B
VCP_VERSION = 0x00
VCP_CAPS = 0xDF

# Write channels, in the order they are attempted.
CHANNEL_VCP10 = "vcp10"
CHANNEL_VCP6B = "vcp6b"
CHANNEL_HL = "hl"
ALL_CHANNELS = (CHANNEL_VCP10, CHANNEL_VCP6B, CHANNEL_HL)

CHANNEL_LABELS = {
    CHANNEL_VCP10: "VCP 0x10",
    CHANNEL_VCP6B: "VCP 0x6B",
    CHANNEL_HL: "High Level API",
}

_ERROR_DDCCI_VCP_NOT_SUPPORTED = 0xC0262582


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

_dxva2.GetVCPFeatureAndVCPFeatureReply.argtypes = [
    w.HANDLE, ctypes.c_ubyte, POINTER(w.DWORD), POINTER(w.DWORD), POINTER(w.DWORD)
]
_dxva2.GetVCPFeatureAndVCPFeatureReply.restype = w.BOOL

_dxva2.SetVCPFeature.argtypes = [w.HANDLE, ctypes.c_ubyte, w.DWORD]
_dxva2.SetVCPFeature.restype = w.BOOL

_dxva2.GetCapabilitiesStringLength.argtypes = [w.HANDLE, POINTER(w.DWORD)]
_dxva2.GetCapabilitiesStringLength.restype = w.BOOL

_dxva2.CapabilitiesRequestAndCapabilitiesReply.argtypes = [
    w.HANDLE, ctypes.c_char_p, w.DWORD
]
_dxva2.CapabilitiesRequestAndCapabilitiesReply.restype = w.BOOL


def _err() -> int:
    return ctypes.get_last_error() & 0xFFFFFFFF


def _hex(value: int) -> str:
    return f"0x{int(value) & 0xFFFFFFFF:08X}"


class DdcMonitor:
    """One physical monitor reached through DDC/CI (or forced DDC)."""

    method = "DDC/CI"

    def __init__(self, hmon, handle, description, rect, owner, force=False,
                 uid=""):
        self._hmon = hmon
        self._handle = handle
        self.description = description.strip() or "外接显示器"
        self.rect = rect
        self.uid = uid
        self._owner = owner  # keeps the PHYSICAL_MONITOR array alive
        self.force = bool(force)
        self.minimum = 0
        self.maximum = 100
        self.channel: str | None = None
        self.caps = 0
        self.caps_error = 0
        self._diagnosis: dict[str, object] = {}
        self._probe()

    # -- probing -----------------------------------------------------
    def _read_vcp(self, code: int) -> tuple[bool, int, int]:
        kind, current, maximum = w.DWORD(), w.DWORD(), w.DWORD()
        ok = bool(_dxva2.GetVCPFeatureAndVCPFeatureReply(
            self._handle, ctypes.c_ubyte(code), byref(kind), byref(current), byref(maximum)
        ))
        return ok, current.value, maximum.value

    def _read_high_level(self) -> tuple[bool, int, int, int]:
        low, cur, high = w.DWORD(), w.DWORD(), w.DWORD()
        ok = bool(_dxva2.GetMonitorBrightness(self._handle, byref(low), byref(cur), byref(high)))
        return ok, low.value, cur.value, high.value

    def _probe(self) -> None:
        caps, color = w.DWORD(), w.DWORD()
        caps_ok = bool(_dxva2.GetMonitorCapabilities(self._handle, byref(caps), byref(color)))
        self.caps = caps.value if caps_ok else 0
        self.caps_error = 0 if caps_ok else _err()

        ok10, cur10, max10 = self._read_vcp(VCP_BRIGHTNESS)
        ok6b, cur6b, max6b = self._read_vcp(VCP_BACKLIGHT)
        okhl, low, curhl, high = self._read_high_level()

        if ok10 and max10 > 0:
            self.channel = CHANNEL_VCP10
            self.minimum, self.maximum = 0, max10
        elif ok6b and max6b > 0:
            self.channel = CHANNEL_VCP6B
            self.minimum, self.maximum = 0, max6b
        elif okhl and high > low:
            self.channel = CHANNEL_HL
            self.minimum, self.maximum = low, high

        self._diagnosis = {
            "caps_ok": caps_ok,
            "caps": self.caps,
            "caps_error": self.caps_error,
            "vcp10": (ok10, cur10, max10),
            "vcp6b": (ok6b, cur6b, max6b),
            "high_level": (okhl, low, curhl, high),
            "channel": self.channel,
        }

    def capabilities_string(self) -> str:
        length = w.DWORD()
        if not _dxva2.GetCapabilitiesStringLength(self._handle, byref(length)):
            return ""
        if length.value <= 1:
            return ""
        buffer = ctypes.create_string_buffer(length.value + 1)
        if not _dxva2.CapabilitiesRequestAndCapabilitiesReply(
            self._handle, buffer, length.value + 1
        ):
            return ""
        return buffer.value.decode("ascii", "ignore")

    @property
    def supported(self) -> bool:
        return self.channel is not None or self.force

    @property
    def hardware_ready(self) -> bool:
        return self.channel is not None

    # -- public -----------------------------------------------------
    def get_percent(self) -> int:
        if self.channel == CHANNEL_HL:
            ok, low, cur, high = self._read_high_level()
            if not ok or high <= low:
                return -1
            return int(round((cur - low) * 100.0 / (high - low)))
        if self.channel in (CHANNEL_VCP10, CHANNEL_VCP6B):
            code = VCP_BRIGHTNESS if self.channel == CHANNEL_VCP10 else VCP_BACKLIGHT
            ok, cur, maximum = self._read_vcp(code)
            if not ok or maximum <= 0:
                return -1
            return int(round(cur * 100.0 / maximum))
        return -1

    def _raw_for(self, channel: str, percent: int) -> int:
        span = max(0, self.maximum - self.minimum)
        return self.minimum + int(round(span * percent / 100.0))

    def _write_channel(self, channel: str, percent: int) -> bool:
        if channel == CHANNEL_HL:
            return bool(_dxva2.SetMonitorBrightness(self._handle, self._raw_for(channel, percent)))
        code = VCP_BRIGHTNESS if channel == CHANNEL_VCP10 else VCP_BACKLIGHT
        raw = int(round(self.maximum * percent / 100.0)) if self.maximum else int(percent)
        return bool(_dxva2.SetVCPFeature(self._handle, ctypes.c_ubyte(code), raw))

    def _verify(self, channel: str, percent: int) -> bool:
        if channel == CHANNEL_HL:
            ok, low, cur, high = self._read_high_level()
            if not ok or high <= low:
                return False
            got = int(round((cur - low) * 100.0 / (high - low)))
        else:
            code = VCP_BRIGHTNESS if channel == CHANNEL_VCP10 else VCP_BACKLIGHT
            ok, cur, maximum = self._read_vcp(code)
            if not ok or maximum <= 0:
                return False
            got = int(round(cur * 100.0 / maximum))
        return abs(got - percent) <= 3

    def set_percent(self, value: int) -> bool:
        value = max(0, min(100, int(value)))
        order: list[str] = []
        if self.channel:
            order.append(self.channel)
        for channel in ALL_CHANNELS:
            if channel not in order:
                order.append(channel)
        if not self.force:
            order = [c for c in order if c == self.channel or self.channel is None]

        for channel in order:
            if not self._write_channel(channel, value):
                continue
            if self._verify(channel, value):
                self.channel = channel
                return True
            # A monitor that cannot be read but accepted the write: trust it
            # only in force mode, where the user explicitly asked for it.
            if self.force and self.channel is None:
                self.channel = channel
                return True
        return False

    def diagnosis(self) -> dict[str, object]:
        info = dict(self._diagnosis)
        info.update({
            "description": self.description,
            "rect": self.rect,
            "force": self.force,
            "uid": self.uid,
            "channel": self.channel,
        })
        return info

    def close(self) -> None:
        try:
            count = len(self._owner)
            _dxva2.DestroyPhysicalMonitors(count, self._owner)
        except Exception:
            pass


def _enumerate_raw():
    found = []

    def _callback(hmon, hdc, lprc, data):
        rect = (lprc.contents.left, lprc.contents.top,
                lprc.contents.right, lprc.contents.bottom)
        found.append((hmon, rect))
        return True

    _user32.EnumDisplayMonitors(None, None, _MONITORENUMPROC(_callback), 0)
    return found


def enumerate_ddc_monitors(force: bool = False):
    """Return every physical monitor, including the ones that refuse DDC.

    ``force=True`` keeps monitors whose DDC handshake failed so that the
    caller can still attempt blind writes and fall back to software dimming.
    """

    monitors = []
    for hmon, rect in _enumerate_raw():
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
            monitor = DdcMonitor(
                hmon,
                entry.hPhysicalMonitor,
                entry.szPhysicalMonitorDescription,
                rect,
                array,
                force=force,
            )
            if monitor.supported:
                monitors.append(monitor)
                usable = True
        if not usable:
            try:
                _dxva2.DestroyPhysicalMonitors(count.value, array)
            except Exception:
                pass
    return monitors
