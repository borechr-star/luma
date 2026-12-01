"""Small JSON config in %APPDATA%\\Luma."""

from __future__ import annotations

import json
import os
from pathlib import Path

APP_DIR_NAME = "Luma"
FILE_NAME = "config.json"

DEFAULTS = {
    "levels": {},
    "last_index": 0,
    "hotkeys": True,
    "start_minimized": False,
    "close_to_tray": True,
    "flyout_enabled": True,
    "tray_hint_shown": False,
    "dock_enabled": True,
    "dock_pos": None,
}


def config_path() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / APP_DIR_NAME / FILE_NAME


class Config:
    def __init__(self, path: Path | None = None) -> None:
        self.path = Path(path) if path else config_path()
        self.data = dict(DEFAULTS)
        self.load()

    def load(self) -> None:
        try:
            with open(self.path, "r", encoding="utf-8") as handle:
                stored = json.load(handle)
            if isinstance(stored, dict):
                self.data = dict(DEFAULTS)
                self.data.update(stored)          # keep keys we do not know yet
                levels = stored.get("levels")
                if isinstance(levels, dict):
                    self.data["levels"] = {str(k): int(v) for k, v in levels.items()
                                           if isinstance(v, (int, float))}
                else:
                    self.data["levels"] = {}
                self.data["last_index"] = int(stored.get("last_index", 0) or 0)
                self.data["hotkeys"] = bool(stored.get("hotkeys", True))
                self.data["close_to_tray"] = bool(stored.get("close_to_tray", True))
                self.data["flyout_enabled"] = bool(stored.get("flyout_enabled", True))
                self.data["tray_hint_shown"] = bool(stored.get("tray_hint_shown", False))
                self.data["dock_enabled"] = bool(stored.get("dock_enabled", True))
                pos = stored.get("dock_pos")
                self.data["dock_pos"] = ([int(pos[0]), int(pos[1])]
                                         if isinstance(pos, (list, tuple)) and len(pos) == 2
                                         else None)
        except (OSError, ValueError):
            pass

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with open(self.path, "w", encoding="utf-8") as handle:
                json.dump(self.data, handle, indent=2, ensure_ascii=False)
        except OSError:
            pass

    # levels -----------------------------------------------------------
    def level_for(self, key: str) -> int | None:
        value = self.data.get("levels", {}).get(key)
        return int(value) if isinstance(value, (int, float)) else None

    def remember(self, key: str, percent: int) -> None:
        self.data.setdefault("levels", {})[key] = int(percent)
