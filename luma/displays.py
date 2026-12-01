"""Display discovery: pick the best backend for every screen on the desk.

Order of preference for one physical screen:

1. DDC/CI hardware control (VCP 0x10 / 0x6B / High Level API, optionally forced)
2. WMI panel control (laptops' internal panel)
3. Software overlay (click-through black layer, colour safe)
4. Gamma ramp (last resort, always available)
"""

from __future__ import annotations

import ctypes
from ctypes import byref
from ctypes import wintypes as w
from dataclasses import dataclass, field

from .backends.ddc import DdcMonitor, enumerate_ddc_monitors
from .backends.gamma import GammaDimmer
from .backends.overlay import OverlayDimmer
from .backends.wmi import enumerate_wmi_panels

_user32 = ctypes.WinDLL("user32", use_last_error=True)

_EDD_GET_DEVICE_INTERFACE_NAME = 0x00000001


class _DISPLAY_DEVICEW(ctypes.Structure):
    _fields_ = [
        ("cb", w.DWORD),
        ("DeviceName", w.WCHAR * 32),
        ("DeviceString", w.WCHAR * 128),
        ("StateFlags", w.DWORD),
        ("DeviceID", w.WCHAR * 128),
        ("DeviceKey", w.WCHAR * 128),
    ]


class _RECT(ctypes.Structure):
    _fields_ = [("left", w.LONG), ("top", w.LONG), ("right", w.LONG), ("bottom", w.LONG)]


class _MONITORINFOEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", w.DWORD),
        ("rcMonitor", _RECT),
        ("rcWork", _RECT),
        ("dwFlags", w.DWORD),
        ("szDevice", w.WCHAR * 32),
    ]


_MONITORENUMPROC = ctypes.WINFUNCTYPE(w.BOOL, w.HMONITOR, w.HDC, ctypes.POINTER(_RECT), w.LPARAM)

_user32.EnumDisplayMonitors.argtypes = [w.HDC, ctypes.c_void_p, _MONITORENUMPROC, w.LPARAM]
_user32.GetMonitorInfoW.argtypes = [w.HMONITOR, ctypes.POINTER(_MONITORINFOEXW)]
_user32.EnumDisplayDevicesW.argtypes = [
    w.LPCWSTR, w.DWORD, ctypes.POINTER(_DISPLAY_DEVICEW), w.DWORD
]


def _uid_of_device(gdi_name: str) -> str:
    """Extract the ``UIDxxxx`` token of a monitor from its GDI device name."""

    device = _DISPLAY_DEVICEW()
    device.cb = ctypes.sizeof(device)
    if not _user32.EnumDisplayDevicesW(gdi_name, 0, byref(device),
                                       _EDD_GET_DEVICE_INTERFACE_NAME):
        return ""
    identifier = device.DeviceID or ""
    marker = identifier.find("UID")
    if marker < 0:
        return ""
    tail = identifier[marker + 3:]
    digits = ""
    for char in tail:
        if char.isdigit():
            digits += char
        else:
            break
    return f"UID{digits}" if digits else ""


def _rect_to_uid() -> dict[tuple[int, int, int, int], str]:
    mapping: dict[tuple[int, int, int, int], str] = {}
    handles: list[tuple[int, int, int, int, str]] = []

    def _callback(hmon, hdc, lprc, data):
        rect = (lprc.contents.left, lprc.contents.top,
                lprc.contents.right, lprc.contents.bottom)
        info = _MONITORINFOEXW()
        info.cbSize = ctypes.sizeof(info)
        name = ""
        if _user32.GetMonitorInfoW(hmon, byref(info)):
            name = info.szDevice
        handles.append((*rect, name))
        return True

    _user32.EnumDisplayMonitors(None, None, _MONITORENUMPROC(_callback), 0)
    for left, top, right, bottom, name in handles:
        mapping[(left, top, right, bottom)] = _uid_of_device(name)
    return mapping


class HybridDimmer:
    """Hardware channel when available, overlay otherwise."""

    def __init__(self, hardware: DdcMonitor | None, software: OverlayDimmer) -> None:
        self.hardware = hardware
        self.software = software
        self._active = "hardware" if hardware is not None and hardware.hardware_ready else "software"

    @property
    def method(self) -> str:
        if self._active == "hardware" and self.hardware is not None:
            return "DDC/CI"
        return "软件调光"

    @property
    def detail(self) -> str:
        if self._active == "hardware" and self.hardware is not None:
            return f"{self.hardware.channel or 'DDC'} · 硬件"
        return "黑色遮罩 · 兼容模式"

    def get_percent(self) -> int:
        if self._active == "hardware" and self.hardware is not None:
            value = self.hardware.get_percent()
            if value >= 0:
                return value
        return self.software.get_percent()

    def set_percent(self, value: int) -> bool:
        value = max(0, min(100, int(value)))
        if self.hardware is not None and self.hardware.set_percent(value):
            if self._active != "hardware":
                self.software.set_percent(100)
                self._active = "hardware"
            return True
        ok = self.software.set_percent(value)
        if ok:
            self._active = "software"
        return ok

    def close(self) -> None:
        if self.hardware is not None:
            try:
                self.hardware.close()
            except Exception:
                pass
        try:
            self.software.close()
        except Exception:
            pass


@dataclass
class Display:
    key: str
    name: str
    method: str
    backend: object
    percent: int = 100
    detail: str = ""
    extra: dict = field(default_factory=dict)

    def read(self) -> int:
        try:
            return int(self.backend.get_percent())
        except Exception:
            return -1

    def write(self, value: int) -> bool:
        try:
            return bool(self.backend.set_percent(value))
        except Exception:
            return False

    @property
    def label(self) -> str:
        return self.name

    def sync_labels(self) -> None:
        """Refresh method / detail strings from the live backend."""

        backend = self.backend
        if hasattr(backend, "method"):
            try:
                self.method = backend.method  # type: ignore[attr-defined]
            except Exception:
                pass
        if hasattr(backend, "detail"):
            try:
                self.detail = backend.detail  # type: ignore[attr-defined]
            except Exception:
                pass


class DisplayManager:
    """Keeps the list of displays and the currently selected one."""

    def __init__(self, force: bool = True) -> None:
        self.force = force
        self.displays: list[Display] = []
        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self.close()
        displays: list[Display] = []
        uids = _rect_to_uid()

        panels = enumerate_wmi_panels()
        panel_uids = {
            panel.instance_name.split("_")[0].split("&")[-1].upper()
            for panel in panels
        }
        panel_uids = {token for token in panel_uids if token.startswith("UID")}

        for index, monitor in enumerate(enumerate_ddc_monitors(force=self.force)):
            monitor.uid = uids.get(monitor.rect, "")
            if monitor.uid and monitor.uid.upper() in panel_uids:
                # The same screen already has a WMI panel, which is the better
                # channel for a laptop's internal display.
                monitor.close()
                continue

            if monitor.hardware_ready:
                displays.append(
                    Display(
                        key=f"ddc:{index}:{monitor.uid or monitor.description}",
                        name=monitor.description,
                        method="DDC/CI",
                        backend=monitor,
                        detail=f"{monitor.channel} · VESA MCCS",
                    )
                )
                continue

            hybrid = HybridDimmer(monitor, OverlayDimmer(monitor.rect))
            displays.append(
                Display(
                    key=f"soft:{index}:{monitor.uid or monitor.description}",
                    name=monitor.description,
                    method="软件调光",
                    backend=hybrid,
                    detail="黑色遮罩 · 兼容模式",
                )
            )

        for panel in panels:
            displays.append(
                Display(
                    key=f"wmi:{panel.instance_name}",
                    name=panel.name,
                    method="WMI",
                    backend=panel,
                    detail="WmiMonitorBrightness",
                )
            )

        if not displays:
            dimmer = GammaDimmer()
            if dimmer.supported:
                try:
                    dimmer.set_percent(100)
                except Exception:
                    pass
                displays.append(
                    Display(
                        key="gamma:primary",
                        name="显示器 1",
                        method="软件调光",
                        backend=dimmer,
                        detail="Gamma ramp",
                    )
                )

        for position, display in enumerate(displays, start=1):
            current = display.read()
            display.percent = current if current >= 0 else 70
            base = display.name.strip() or f"显示器 {position}"
            display.name = f"显示器 {position} · {base}"

        self.displays = displays

    def close(self) -> None:
        for display in self.displays:
            closer = getattr(display.backend, "close", None)
            if closer:
                try:
                    closer()
                except Exception:
                    pass
        self.displays = []

    def __len__(self) -> int:
        return len(self.displays)

    def __iter__(self):
        return iter(self.displays)
