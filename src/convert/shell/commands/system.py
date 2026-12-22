"""Shell housekeeping commands: help, status, clear, exit (placeholder)."""

from __future__ import annotations

import argparse
import os

from convert.shell import ui
from convert.shell.registry import CommandError, ExitShell, Registry, ShellParser, split_line


def register(registry: Registry) -> None:
    @registry.add(
        "help",
        "Show commands, or details for one: help convert pdf",
        configure=lambda p: p.add_argument("topic", nargs="*", help="Command words, e.g. 'convert pdf'."),
    )
    def help_command(args: argparse.Namespace) -> None:
        words = split_line(" ".join(args.topic))
        node, rest = registry.resolve(words)
        if rest:
            raise CommandError(f"No help for '{' '.join(args.topic)}'.")
        if node.handler is None or node.is_group:
            registry.show_group(node)
            if not node.name:
                ui.info("\nQuick start:")
                ui.info("  help                            show available commands")
                ui.info("  convert pdf <files>             convert PDFs to Markdown")
                ui.info("\nTip: add -h to any command for its options")
            return
        parser: ShellParser = node.build_parser()
        parser.print_help()

    @registry.add("clear", "Clear the screen", aliases=("cls",))
    def clear(args: argparse.Namespace) -> None:
        os.system("cls" if os.name == "nt" else "clear")

    @registry.add("exit", "Leave the shell", aliases=("quit", "q"))
    def exit_shell(args: argparse.Namespace) -> None:
        raise ExitShell
