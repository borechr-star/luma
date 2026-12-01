"""Entry point for source runs and the PyInstaller build."""

from __future__ import annotations

import io
import sys

from luma.cli import main


class _NullStream(io.TextIOBase):
    """Swallows output when the windowed exe has no console attached."""

    def write(self, text: str) -> int:  # noqa: D102
        return len(text)


_INVALID_HANDLE = 0xFFFFFFFFFFFFFFFF
_FILE_TYPE_DISK = 1
_FILE_TYPE_CHAR = 2
_FILE_TYPE_PIPE = 3


def _prepare_output() -> None:
    """Give a windowed build a usable stdout when it was started with one.

    Two cases matter for ``Luma.exe --diag``:

    * started from a shell -> the parent pipes stdout, the handle is a pipe
      or a file, so wrap it as UTF-8 and keep writing;
    * started from a real console -> attach and write through ``CONOUT$``.
    """

    if not getattr(sys, "frozen", False):
        return
    try:
        import ctypes
        import msvcrt
        import os

        kernel32 = ctypes.windll.kernel32
        opened: set[int] = set()
        for std_id, attribute in ((-11, "stdout"), (-12, "stderr")):
            handle = kernel32.GetStdHandle(std_id)
            value = handle & _INVALID_HANDLE
            if not value or value in opened:
                continue
            if kernel32.GetFileType(handle) not in (_FILE_TYPE_DISK, _FILE_TYPE_PIPE):
                continue
            descriptor = msvcrt.open_osfhandle(value, os.O_WRONLY)
            opened.add(value)
            setattr(
                sys,
                attribute,
                io.TextIOWrapper(
                    io.FileIO(descriptor, "w", closefd=False),
                    encoding="utf-8",
                    newline="\n",
                    write_through=True,
                ),
            )
        if sys.stdout is not None and sys.stderr is not None:
            return
        if kernel32.AttachConsole(-1):  # ATTACH_PARENT_PROCESS
            kernel32.SetConsoleOutputCP(65001)
            kernel32.SetConsoleCP(65001)
            if sys.stdout is None:
                sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)
            if sys.stderr is None:
                sys.stderr = open("CONOUT$", "w", encoding="utf-8", buffering=1)
    except Exception:
        pass


if __name__ == "__main__":
    _prepare_output()
    if sys.stdout is None:
        sys.stdout = _NullStream()
    if sys.stderr is None:
        sys.stderr = _NullStream()
    sys.exit(main())
