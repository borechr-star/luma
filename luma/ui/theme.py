"""Colours and fonts for the Luma window."""

from __future__ import annotations

BG = "#0E1014"
SURFACE = "#15181E"
SURFACE_HI = "#1C2029"
TRACK = "#2E3441"
TEXT = "#F3F5F9"
MUTED = "#8B94A6"
FAINT = "#5D6574"

ACCENT = "#F7B955"
ACCENT_SOFT = "#FFDCA4"
ACCENT_DEEP = "#D1902F"

FONT = "Segoe UI"
FONT_LIGHT = "Segoe UI Light"
FONT_SEMI = "Segoe UI Semibold"


def _clamp(value: float) -> int:
    return max(0, min(255, int(round(value))))


def blend(color_a: str, color_b: str, t: float) -> str:
    """Linear interpolation between two ``#rrggbb`` colours."""
    t = max(0.0, min(1.0, t))
    a = [int(color_a[i:i + 2], 16) for i in (1, 3, 5)]
    b = [int(color_b[i:i + 2], 16) for i in (1, 3, 5)]
    mixed = [_clamp(a[i] + (b[i] - a[i]) * t) for i in range(3)]
    return "#%02x%02x%02x" % tuple(mixed)
