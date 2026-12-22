"""Command-line entry point for the PDF to Markdown converter.

Running ``convert`` with no arguments opens the interactive shell.
For automation the same commands can be run non-interactively with ``-c`` or ``--script``.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Iterable, Sequence
from pathlib import Path

from convert import __version__
from convert.shell import ui
from convert.shell.commands import build_registry
from convert.shell.registry import ExitShell, Registry
from convert.shell.repl import run_shell


def build_parser() -> argparse.ArgumentParser:
    """Build the parser for the launcher itself (not for shell commands)."""
    parser = argparse.ArgumentParser(
        prog="convert",
        description="PDF to Markdown converter.",
        epilog="With no options the interactive shell starts. Type 'help' inside it.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    parser.add_argument(
        "-c",
        "--command",
        action="append",
        default=[],
        metavar="CMD",
        help="Run a shell command and exit. Repeat the option to run several in order.",
    )
    parser.add_argument(
        "--script",
        type=Path,
        metavar="FILE",
        help="Run the commands in FILE (one per line, '#' starts a comment) and exit.",
    )
    return parser


def run_batch(registry: Registry, lines: Iterable[str]) -> int:
    """Run commands one after another, stopping at the first failure."""
    for line in lines:
        text = line.strip()
        if not text or text.startswith("#"):
            continue
        print(f"{ui.style('>', 'dim')} {text}")
        try:
            ok = registry.run(None, text)
        except ExitShell:
            return 0
        if not ok:
            return 1
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """Start the shell, or run the commands given with ``-c`` / ``--script``."""
    args = build_parser().parse_args(argv)
    registry = build_registry()

    if args.script or args.command:
        lines: list[str] = []
        if args.script:
            try:
                lines.extend(args.script.read_text(encoding="utf-8").splitlines())
            except OSError as error:
                ui.error(f"Cannot read script '{args.script}': {error}")
                return 2
        lines.extend(args.command)
        return run_batch(registry, lines)

    return run_shell(registry)


if __name__ == "__main__":
    sys.exit(main())
