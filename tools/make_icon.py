"""Generate the Luma app icon (assets/icon.ico + assets/icon.png)."""

from __future__ import annotations

import math
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter

SIZE = 512
ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"

BG_TOP = (24, 27, 34)
BG_BOTTOM = (13, 15, 20)
SUN_INNER = (255, 226, 176)
SUN_OUTER = (240, 160, 58)
RAY = (247, 185, 85)


def _vertical_gradient(size: int) -> Image.Image:
    image = Image.new("RGB", (1, size))
    pixels = image.load()
    for y in range(size):
        t = y / (size - 1)
        pixels[0, y] = tuple(int(BG_TOP[i] + (BG_BOTTOM[i] - BG_TOP[i]) * t) for i in range(3))
    return image.resize((size, size))


def _rounded_mask(size: int, radius: int) -> Image.Image:
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, size - 1, size - 1), radius=radius, fill=255)
    return mask


def build() -> Image.Image:
    base = _vertical_gradient(SIZE).convert("RGBA")
    base.putalpha(_rounded_mask(SIZE, 118))

    canvas = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    canvas.paste(base, (0, 0), base)

    draw = ImageDraw.Draw(canvas)
    centre = SIZE / 2
    # sun disc with a warm radial gradient
    for radius in range(112, 0, -1):
        t = radius / 112
        colour = tuple(
            int(SUN_OUTER[i] + (SUN_INNER[i] - SUN_OUTER[i]) * (1 - t)) for i in range(3)
        )
        draw.ellipse((centre - radius, centre - radius, centre + radius, centre + radius),
                     fill=colour + (255,))

    # eight rays
    for index in range(8):
        angle = math.radians(index * 45)
        x0 = centre + math.cos(angle) * 148
        y0 = centre + math.sin(angle) * 148
        x1 = centre + math.cos(angle) * 196
        y1 = centre + math.sin(angle) * 196
        draw.line((x0, y0, x1, y1), fill=RAY + (255,), width=26)
        draw.ellipse((x1 - 13, y1 - 13, x1 + 13, y1 + 13), fill=RAY + (255,))

    glow = canvas.filter(ImageFilter.GaussianBlur(26))
    canvas = Image.alpha_composite(glow, canvas)
    return canvas


def main() -> None:
    ASSETS.mkdir(parents=True, exist_ok=True)
    icon = build()
    icon.save(ASSETS / "icon.png")
    icon.save(ASSETS / "icon.ico",
              sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    print("written:", ASSETS / "icon.ico")


if __name__ == "__main__":
    main()
