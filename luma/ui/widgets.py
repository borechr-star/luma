"""Custom dark widgets: rounded pill button and the brightness slider."""

from __future__ import annotations

import tkinter as tk

from . import theme

_PAD = 16


def round_rect(canvas: tk.Canvas, x0, y0, x1, y1, radius, **kwargs):
    """Draw a rounded rectangle as a smoothed polygon."""
    radius = min(radius, (x1 - x0) / 2, (y1 - y0) / 2)
    points = [
        x0 + radius, y0, x1 - radius, y0, x1, y0,
        x1, y0 + radius, x1, y1 - radius, x1, y1,
        x1 - radius, y1, x0 + radius, y1, x0, y1,
        x0, y1 - radius, x0, y0 + radius, x0, y0,
    ]
    return canvas.create_polygon(points, smooth=True, **kwargs)


class PillButton(tk.Canvas):
    """Small rounded button used for presets and display tabs."""

    def __init__(self, master, text, command=None, width=54, height=26,
                 active=False, font_size=9, bg=None, **kwargs):
        super().__init__(master, width=width, height=height, bg=bg or theme.BG,
                         highlightthickness=0, bd=0, **kwargs)
        self._text = text
        self._command = command
        self._active = active
        self._hover = False
        self._font_size = font_size
        self.configure(cursor="hand2")
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)
        self._render()

    def set_active(self, active: bool) -> None:
        if self._active != active:
            self._active = active
            self._render()

    def _on_enter(self, _event=None):
        self._hover = True
        self._render()

    def _on_leave(self, _event=None):
        self._hover = False
        self._render()

    def _on_click(self, _event=None):
        if self._command:
            self._command()

    def _render(self) -> None:
        self.delete("all")
        width = int(self["width"])
        height = int(self["height"])
        if self._active:
            fill, text_color, border = theme.ACCENT, "#22180A", theme.ACCENT
        elif self._hover:
            fill, text_color, border = theme.SURFACE_HI, theme.TEXT, theme.TRACK
        else:
            fill, text_color, border = theme.SURFACE, theme.MUTED, theme.TRACK
        round_rect(self, 1, 1, width - 1, height - 1, height / 2,
                   fill=fill, outline=border, width=1)
        self.create_text(width / 2, height / 2 + 1, text=self._text,
                         fill=text_color, font=(theme.FONT, self._font_size))


class Slider(tk.Canvas):
    """Flat canvas slider with a warm gradient fill."""

    MIN = 0
    MAX = 100

    def __init__(self, master, command=None, width=380, height=42, bg=None, **kwargs):
        super().__init__(master, width=width, height=height, bg=bg or theme.BG,
                         highlightthickness=0, bd=0, **kwargs)
        self._value = 70
        self._command = command
        self._hover = False
        self._drag = False
        self.configure(cursor="hand2")
        self.bind("<Configure>", lambda _e: self._render())
        self.bind("<Button-1>", self._on_press)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._on_release)
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<MouseWheel>", self._on_wheel)

    # ------------------------------------------------------------------
    @property
    def value(self) -> int:
        return self._value

    def set(self, value: int, notify: bool = False) -> None:
        value = max(self.MIN, min(self.MAX, int(round(value))))
        if value == self._value and not notify:
            self._render()
            return
        self._value = value
        self._render()
        if notify and self._command:
            self._command(value, False)

    # ------------------------------------------------------------------
    def _geometry(self):
        width = self.winfo_width() or int(self["width"])
        height = self.winfo_height() or int(self["height"])
        return _PAD, width - _PAD, height // 2

    def _value_at(self, x: float) -> int:
        x0, x1, _ = self._geometry()
        span = max(1.0, x1 - x0)
        ratio = (x - x0) / span
        return max(self.MIN, min(self.MAX, int(round(ratio * 100))))

    def _on_press(self, event):
        self._drag = True
        self.set(self._value_at(event.x), notify=True)

    def _on_drag(self, event):
        self.set(self._value_at(event.x), notify=True)

    def _on_release(self, _event):
        self._drag = False
        self._render()
        if self._command:
            self._command(self._value, True)

    def _on_enter(self, _event):
        self._hover = True
        self._render()

    def _on_leave(self, _event):
        self._hover = False
        self._render()

    def _on_wheel(self, event):
        step = 5 if event.delta > 0 else -5
        self.set(self._value + step, notify=True)
        if self._command:
            self._command(self._value, True)
        return "break"

    # ------------------------------------------------------------------
    def _render(self) -> None:
        self.delete("all")
        x0, x1, cy = self._geometry()
        if x1 <= x0:
            return

        self.create_line(x0, cy, x1, cy, fill=theme.TRACK, width=6, capstyle="round")

        ratio = (self._value - self.MIN) / (self.MAX - self.MIN)
        knob_x = x0 + (x1 - x0) * ratio
        fill_end = max(x0, knob_x)

        steps = int(fill_end - x0)
        if steps > 1:
            for step in range(steps):
                tint = theme.blend(theme.ACCENT_DEEP, theme.ACCENT_SOFT,
                                   step / max(1, steps - 1))
                self.create_line(x0 + step, cy - 3, x0 + step, cy + 3, fill=tint)
            self.create_line(x0, cy, x0 + 1, cy, width=6, capstyle="round",
                             fill=theme.ACCENT_DEEP)

        radius = 11 if (self._hover or self._drag) else 10
        self.create_oval(knob_x - radius - 3, cy - radius - 3,
                         knob_x + radius + 3, cy + radius + 3,
                         fill=theme.SURFACE_HI, outline="")
        self.create_oval(knob_x - radius, cy - radius,
                         knob_x + radius, cy + radius,
                         fill="#FFFFFF", outline=theme.ACCENT, width=2)
