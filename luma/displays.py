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


# -- DisplayConfig: which monitor is really being scanned out ------------
_QDC_ONLY_ACTIVE_PATHS = 0x00000002


class _LUID(ctypes.Structure):
    _fields_ = [("LowPart", w.DWORD), ("HighPart", w.LONG)]


class _PATH_SOURCE_INFO(ctypes.Structure):
    _fields_ = [("adapterId", _LUID), ("id", w.DWORD), ("modeInfoIdx", w.DWORD),
                ("statusFlags", w.DWORD)]


class _RATIONALE(ctypes.Structure):
    _fields_ = [("Numerator", w.DWORD), ("Denominator", w.DWORD)]


class _PATH_TARGET_INFO(ctypes.Structure):
    _fields_ = [
        ("adapterId", _LUID), ("id", w.DWORD), ("modeInfoIdx", w.DWORD),
        ("outputTechnology", w.DWORD), ("rotation", w.DWORD), ("scaling", w.DWORD),
        ("refreshRate", _RATIONALE), ("scanLineOrdering", w.DWORD),
        ("targetAvailable", w.BOOL), ("statusFlags", w.DWORD),
    ]


class _DISPLAYCONFIG_PATH_INFO(ctypes.Structure):
    _fields_ = [("sourceInfo", _PATH_SOURCE_INFO), ("targetInfo", _PATH_TARGET_INFO),
                ("flags", w.DWORD)]


class _DISPLAYCONFIG_MODE_INFO(ctypes.Structure):
    _fields_ = [("infoType", w.DWORD), ("id", w.DWORD), ("adapterId", _LUID),
                ("pad", ctypes.c_ulonglong * 4)]


class _DEVICE_INFO_HEADER(ctypes.Structure):
    _fields_ = [("type", w.DWORD), ("size", w.DWORD), ("adapterId", _LUID), ("id", w.DWORD)]


class _TARGET_DEVICE_NAME(ctypes.Structure):
    _fields_ = [
        ("header", _DEVICE_INFO_HEADER), ("flags", w.DWORD), ("outputTechnology", w.DWORD),
        ("edidManufactureId", w.WORD), ("edidProductCodeId", w.WORD),
        ("connectorInstance", w.DWORD),
        ("monitorFriendlyDeviceName", w.WCHAR * 64),
        ("monitorDevicePath", w.WCHAR * 128),
    ]


class _SOURCE_DEVICE_NAME(ctypes.Structure):
    _fields_ = [("header", _DEVICE_INFO_HEADER), ("viewGdiDeviceName", w.WCHAR * 32)]


_user32.GetDisplayConfigBufferSizes.argtypes = [w.UINT, ctypes.POINTER(w.UINT), ctypes.POINTER(w.UINT)]
_user32.QueryDisplayConfig.argtypes = [
    w.UINT, ctypes.POINTER(w.UINT), ctypes.POINTER(_DISPLAYCONFIG_PATH_INFO),
    ctypes.POINTER(w.UINT), ctypes.POINTER(_DISPLAYCONFIG_MODE_INFO), ctypes.c_void_p,
]
_user32.DisplayConfigGetDeviceInfo.argtypes = [ctypes.c_void_p]


def _uid_from_path(path: str) -> str:
    """``\\\\?\\DISPLAY#HKM2380#5&..&UID4352#{guid}`` -> ``UID4352``."""

    if not path:
        return ""
    marker = path.find("UID")
    if marker < 0:
        return ""
    digits = ""
    for char in path[marker + 3:]:
        if char.isdigit():
            digits += char
        else:
            break
    return f"UID{digits}" if digits else ""


def _active_target_map() -> dict[str, str]:
    """Map GDI device name -> UID of the monitor actually being displayed.

    ``EnumDisplayDevices(gdi, 0)`` returns the *first* child monitor, which on a
    laptop with a closed lid is the internal panel even though the external one
    is the active target. DisplayConfig knows the truth.
    """

    result: dict[str, str] = {}
    try:
        paths_count, modes_count = w.UINT(), w.UINT()
        if _user32.GetDisplayConfigBufferSizes(
            _QDC_ONLY_ACTIVE_PATHS, byref(paths_count), byref(modes_count)
        ) != 0 or not paths_count.value:
            return result
        paths = (_DISPLAYCONFIG_PATH_INFO * paths_count.value)()
        modes = (_DISPLAYCONFIG_MODE_INFO * max(1, modes_count.value))()
        if _user32.QueryDisplayConfig(
            _QDC_ONLY_ACTIVE_PATHS, byref(paths_count), paths,
            byref(modes_count), modes, None
        ) != 0:
            return result

        for index in range(paths_count.value):
            source = _SOURCE_DEVICE_NAME()
            source.header.type = 1  # GET_SOURCE_NAME
            source.header.size = ctypes.sizeof(source)
            source.header.adapterId = paths[index].sourceInfo.adapterId
            source.header.id = paths[index].sourceInfo.id
            if _user32.DisplayConfigGetDeviceInfo(byref(source)) != 0:
                continue

            target = _TARGET_DEVICE_NAME()
            target.header.type = 2  # GET_TARGET_NAME
            target.header.size = ctypes.sizeof(target)
            target.header.adapterId = paths[index].targetInfo.adapterId
            target.header.id = paths[index].targetInfo.id
            if _user32.DisplayConfigGetDeviceInfo(byref(target)) != 0:
                continue

            uid = _uid_from_path(target.monitorDevicePath or "")
            if uid and source.viewGdiDeviceName:
                result[source.viewGdiDeviceName.upper()] = uid.upper()
    except Exception:
        return result
    return result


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
    active = _active_target_map()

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
        uid = active.get((name or "").upper(), "") or _uid_of_device(name)
        mapping[(left, top, right, bottom)] = uid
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
        active_uids = set(_active_target_map().values())

        def _panel_uid(panel) -> str:
            # InstanceName: DISPLAY\CSW1652\5&61340b0&0&UID4357_0
            token = panel.instance_name.split("_")[0].split("&")[-1].upper()
            return token if token.startswith("UID") else ""

        if active_uids:
            # Hide the internal panel while it is not scanned out (lid closed):
            # adjusting it would look like "nothing happens".
            panels = [panel for panel in panels if _panel_uid(panel) in active_uids]

        panel_uids = {_panel_uid(panel) for panel in panels if _panel_uid(panel)}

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
