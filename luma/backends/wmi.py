"""WMI backend (``root\\WMI``) - the channel laptops use for their internal panel.

``WmiMonitorBrightness`` exposes the current level and
``WmiMonitorBrightnessMethods.WmiSetBrightness`` writes a new one.
comtypes handles the IDispatch plumbing; every call stays on the GUI thread.
"""

from __future__ import annotations

import threading

WMI_NAMESPACE = "root\\wmi"
_QUERY_LEVEL = "SELECT * FROM WmiMonitorBrightness"
_QUERY_METHODS = "SELECT * FROM WmiMonitorBrightnessMethods"
_QUERY_ID = "SELECT * FROM WmiMonitorID"


def _comtypes():
    try:
        import comtypes.client  # noqa: F401
    except Exception:
        return None
    return comtypes.client


def _decode_id(values) -> str:
    """Decode the uint16 arrays WmiMonitorID returns into text."""
    if not values:
        return ""
    try:
        chars = [chr(int(v)) for v in values if int(v) != 0]
    except Exception:
        return ""
    return "".join(chars).strip()


def _friendly_names(service) -> dict:
    names = {}
    try:
        rows = service.ExecQuery(_QUERY_ID)
    except Exception:
        return names
    try:
        count = rows.Count
    except Exception:
        count = 0
    for index in range(count):
        try:
            row = rows.ItemIndex(index)
            props = row.Properties_
            instance = props.Item("InstanceName").Value
            friendly = _decode_id(props.Item("UserFriendlyName").Value)
            if friendly:
                names[instance] = friendly
        except Exception:
            continue
    return names


class WmiPanel:
    """One internal panel reachable through WMI."""

    method = "WMI"

    def __init__(self, service, index, instance_name, friendly_name):
        self._service = service
        self.index = index
        self.instance_name = instance_name
        self.name = friendly_name or "内置显示器"
        self._lock = threading.Lock()
        self._methods = None
        self._params = None
        self._prepare_method()

    def _prepare_method(self) -> None:
        methods = self._service.ExecQuery(_QUERY_METHODS)
        target = None
        try:
            total = methods.Count
        except Exception:
            total = 0
        for position in range(total):
            candidate = methods.ItemIndex(position)
            try:
                path = candidate.Properties_.Item("InstanceName").Value
            except Exception:
                continue
            if path == self.instance_name:
                target = candidate
                break
        if target is None and total:
            target = methods.ItemIndex(min(self.index, total - 1))
        if target is None:
            raise RuntimeError("WmiSetBrightness 不可用")
        method = target.Methods_("WmiSetBrightness")
        params = method.InParameters.SpawnInstance_()
        params.Properties_.Item("Timeout").Value = 0xFFFFFFFF
        self._methods = target
        self._params = params

    @property
    def supported(self) -> bool:
        return self._methods is not None

    def get_percent(self) -> int:
        try:
            rows = self._service.ExecQuery(_QUERY_LEVEL)
            row = rows.ItemIndex(self.index)
            value = row.Properties_.Item("CurrentBrightness").Value
            return max(0, min(100, int(value)))
        except Exception:
            return -1

    def set_percent(self, value: int) -> bool:
        value = max(0, min(100, int(value)))
        with self._lock:
            try:
                self._params.Properties_.Item("Brightness").Value = value
                self._methods.ExecMethod_("WmiSetBrightness", self._params)
                return True
            except Exception:
                return False


def enumerate_wmi_panels():
    """Return the WMI controllable panels of this machine."""

    client = _comtypes()
    if client is None:
        return []
    try:
        locator = client.CreateObject("WbemScripting.SWbemLocator")
        service = locator.ConnectServer(".", WMI_NAMESPACE)
        rows = service.ExecQuery(_QUERY_LEVEL)
        total = rows.Count
    except Exception:
        return []

    names = _friendly_names(service)
    panels = []
    for index in range(total):
        try:
            row = rows.ItemIndex(index)
            instance = row.Properties_.Item("InstanceName").Value
        except Exception:
            continue
        try:
            panel = WmiPanel(service, index, instance, names.get(instance, ""))
        except Exception:
            continue
        if panel.supported:
            panels.append(panel)
    return panels
