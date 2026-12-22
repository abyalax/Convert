"""The interactive prompt loop."""

from __future__ import annotations

import sys
from pathlib import Path

from prompt_toolkit import PromptSession
from prompt_toolkit.application import get_app
from prompt_toolkit.auto_suggest import AutoSuggestFromHistory
from prompt_toolkit.history import FileHistory, History, InMemoryHistory
from prompt_toolkit.styles import Style

from convert import __version__
from convert.shell import ui
from convert.shell.completer import ShellCompleter, usage_hint
from convert.shell.registry import ExitShell, Registry

HISTORY_FILE = Path.home() / ".convert_history"

_STYLE = Style.from_dict(
    {
        "prompt": "bold ansicyan",
        "context": "ansibrightblack",
        "bottom-toolbar": "noreverse bg:default fg:ansibrightblack",
    }
)


def banner() -> str:
    return (
        f"convert {__version__} - interactive shell\n"
        "Type a command and press Tab for suggestions. 'help' lists commands, 'exit' quits.\n"
    )


def run_shell(registry: Registry) -> int:
    """Read commands until the user exits. Returns the process exit code."""
    print(banner())
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        return _run_plain(registry)

    prompt = PromptSession(
        message=_prompt_message,
        completer=ShellCompleter(registry),
        auto_suggest=AutoSuggestFromHistory(),
        history=_history(),
        complete_while_typing=True,
        bottom_toolbar=lambda: usage_hint(registry, get_app().current_buffer.text),
        style=_STYLE,
    )
    while True:
        try:
            line = prompt.prompt()
        except KeyboardInterrupt:
            continue
        except EOFError:
            break
        try:
            registry.run(None, line)
        except ExitShell:
            break
    return 0


def _run_plain(registry: Registry) -> int:
    """Fallback for piped input, where prompt_toolkit cannot draw a prompt."""
    for line in sys.stdin:
        try:
            registry.run(None, line)
        except ExitShell:
            break
    return 0


def _prompt_message() -> list[tuple[str, str]]:
    return [("class:prompt", "convert"), ("class:context", ""), ("class:prompt", "> ")]


def _history() -> History:
    try:
        HISTORY_FILE.touch(exist_ok=True)
        return FileHistory(str(HISTORY_FILE))
    except OSError:
        ui.warn("Command history is disabled (cannot write ~/.convert_history).")
        return InMemoryHistory()
