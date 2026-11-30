"""Entry point for source runs and the PyInstaller build."""

from __future__ import annotations

import io
import sys

from luma.cli import main


class _NullStream(io.TextIOBase):
    """Swallows output when the windowed exe has no console attached."""

    def write(self, text: str) -> int:  # noqa: D102
        return len(text)


if __name__ == "__main__":
    if sys.stdout is None:
        sys.stdout = _NullStream()
    if sys.stderr is None:
        sys.stderr = _NullStream()
    sys.exit(main())
