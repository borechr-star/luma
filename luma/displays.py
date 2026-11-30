"""Display discovery: pick the best backend for every screen on the desk."""

from __future__ import annotations

from dataclasses import dataclass, field

from .backends.ddc import enumerate_ddc_monitors
from .backends.gamma import GammaDimmer
from .backends.wmi import enumerate_wmi_panels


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


class DisplayManager:
    """Keeps the list of displays and the currently selected one."""

    def __init__(self) -> None:
        self.displays: list[Display] = []
        self.refresh()

    # ------------------------------------------------------------------
    def refresh(self) -> None:
        self.close()
        displays: list[Display] = []

        for index, monitor in enumerate(enumerate_ddc_monitors()):
            displays.append(
                Display(
                    key=f"ddc:{index}:{monitor.description}",
                    name=monitor.description,
                    method="DDC/CI",
                    backend=monitor,
                    detail="VESA MCCS",
                )
            )

        for panel in enumerate_wmi_panels():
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
