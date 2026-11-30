"""Grab the Luma window into a PNG (works even when the window is occluded)."""

from __future__ import annotations

import ctypes
import sys
from ctypes import POINTER, byref
from ctypes import wintypes as w

from PIL import Image

user32 = ctypes.WinDLL("user32", use_last_error=True)
gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)

user32.FindWindowW.restype = w.HWND
user32.FindWindowW.argtypes = [w.LPCWSTR, w.LPCWSTR]
user32.GetWindowRect.argtypes = [w.HWND, POINTER(w.RECT)]
user32.GetWindowDC.restype = w.HDC
user32.GetWindowDC.argtypes = [w.HWND]
user32.PrintWindow.argtypes = [w.HWND, w.HDC, w.UINT]
gdi32.CreateCompatibleDC.restype = w.HDC
gdi32.CreateCompatibleDC.argtypes = [w.HDC]
gdi32.CreateCompatibleBitmap.restype = w.HANDLE
gdi32.CreateCompatibleBitmap.argtypes = [w.HDC, ctypes.c_int, ctypes.c_int]
gdi32.SelectObject.argtypes = [w.HDC, w.HANDLE]


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", w.DWORD), ("biWidth", w.LONG), ("biHeight", w.LONG),
        ("biPlanes", w.WORD), ("biBitCount", w.WORD), ("biCompression", w.DWORD),
        ("biSizeImage", w.DWORD), ("biXPelsPerMeter", w.LONG),
        ("biYPelsPerMeter", w.LONG), ("biClrUsed", w.DWORD), ("biClrImportant", w.DWORD),
    ]


gdi32.SelectObject.restype = w.HANDLE
gdi32.GetDIBits.argtypes = [w.HDC, w.HANDLE, w.UINT, w.UINT, ctypes.c_void_p,
                            ctypes.POINTER(BITMAPINFOHEADER), w.UINT]
gdi32.GetDIBits.restype = ctypes.c_int
gdi32.DeleteObject.argtypes = [w.HANDLE]
gdi32.DeleteDC.argtypes = [w.HDC]
user32.ReleaseDC.argtypes = [w.HWND, w.HDC]


def capture(title: str, output: str) -> int:
    hwnd = user32.FindWindowW(None, title)
    if not hwnd:
        print(f"window not found: {title}")
        return 1
    rect = w.RECT()
    user32.GetWindowRect(hwnd, byref(rect))
    width = rect.right - rect.left
    height = rect.bottom - rect.top
    window_dc = user32.GetWindowDC(hwnd)
    memory_dc = gdi32.CreateCompatibleDC(window_dc)
    bitmap = gdi32.CreateCompatibleBitmap(window_dc, width, height)
    gdi32.SelectObject(memory_dc, bitmap)
    user32.PrintWindow(hwnd, memory_dc, 2)

    header = BITMAPINFOHEADER()
    header.biSize = ctypes.sizeof(BITMAPINFOHEADER)
    header.biWidth = width
    header.biHeight = -height
    header.biPlanes = 1
    header.biBitCount = 32
    buffer = ctypes.create_string_buffer(width * height * 4)
    gdi32.GetDIBits(memory_dc, bitmap, 0, height, buffer, byref(header), 0)
    image = Image.frombuffer("RGB", (width, height), buffer, "raw", "BGRX", 0, 1)
    image.save(output)
    print(f"saved {output} ({width}x{height})")
    return 0


if __name__ == "__main__":
    title = sys.argv[1] if len(sys.argv) > 1 else "Luma"
    out = sys.argv[2] if len(sys.argv) > 2 else "window.png"
    raise SystemExit(capture(title, out))
