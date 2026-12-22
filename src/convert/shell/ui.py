"""Plain-text output helpers used by every command.

Colour is only used on a real terminal and is switched off by the ``NO_COLOR``
environment variable, so piped output and logs stay clean.
"""

from __future__ import annotations

import os
import sys
from collections.abc import Sequence

_CODES = {"bold": "1", "dim": "2", "red": "31", "green": "32", "yellow": "33", "cyan": "36"}


def _color_enabled() -> bool:
    return sys.stdout.isatty() and "NO_COLOR" not in os.environ


def style(text: str, *names: str) -> str:
    """Wrap ``text`` in ANSI codes when colour is enabled."""
    if not names or not _color_enabled():
        return text
    codes = ";".join(_CODES[name] for name in names)
    return f"\033[{codes}m{text}\033[0m"


def info(message: str) -> None:
    print(message)


def success(message: str) -> None:
    print(f"{style('OK', 'green', 'bold')} {message}")


def warn(message: str) -> None:
    print(f"{style('Warning:', 'yellow', 'bold')} {message}")


def error(message: str) -> None:
    print(f"{style('Error:', 'red', 'bold')} {message}")


def hint(*commands: str) -> None:
    """Suggest what to type next."""
    if not commands:
        return
    label = style("Next:", "cyan", "bold")
    print(f"{label} " + "   ".join(style(command, "cyan") for command in commands))


def heading(title: str) -> None:
    print(style(title, "bold"))


def table(headers: Sequence[str], rows: Sequence[Sequence[object]], *, indent: int = 2) -> None:
    """Print left-aligned columns separated by two spaces."""
    cells = [[str(cell) for cell in row] for row in rows]
    widths = [len(header) for header in headers]
    for row in cells:
        for position, cell in enumerate(row):
            widths[position] = max(widths[position], len(cell))
    pad = " " * indent
    print(pad + style("  ".join(h.ljust(w) for h, w in zip(headers, widths, strict=True)), "dim"))
    for row in cells:
        print(pad + "  ".join(c.ljust(w) for c, w in zip(row, widths, strict=True)).rstrip())
