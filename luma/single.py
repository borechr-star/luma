"""Single-instance guard shared by the GUI and the gamma backend."""

from __future__ import annotations

import ctypes

_ERROR_ALREADY_EXISTS = 183
_MUTEX_NAME = "Global\\LumaSingleInstance"

_handle = None


def _create():
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.CreateMutexW.restype = ctypes.c_void_p
    kernel32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
    kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
    ctypes.set_last_error(0)
    handle = kernel32.CreateMutexW(None, False, _MUTEX_NAME)
    return kernel32, handle, ctypes.get_last_error()


def acquire() -> bool:
    """Take the GUI mutex; False when another instance already owns it."""

    global _handle
    try:
        kernel32, handle, error = _create()
        if not handle:
            return True
        if error == _ERROR_ALREADY_EXISTS:
            kernel32.CloseHandle(handle)
            return False
        _handle = handle
        return True
    except Exception:
        return True


def in_use() -> bool:
    """Is *another* Luma process running right now?"""

    if _handle:
        # We own the mutex ourselves, so nobody else is holding it.
        return False
    try:
        kernel32, handle, error = _create()
        if handle:
            kernel32.CloseHandle(handle)
        return error == _ERROR_ALREADY_EXISTS
    except Exception:
        return False
