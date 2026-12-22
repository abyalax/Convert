"""Command tree for the interactive shell.

Commands form a two-level tree: a *main command* (``slice``) holds *sub commands*
(``slice grid``). Every leaf owns an argparse parser for its flags, so help text,
validation and tab completion all come from one definition.
"""

from __future__ import annotations

import argparse
import shlex
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from difflib import get_close_matches
from typing import TYPE_CHECKING, NoReturn

from convert.shell.errors import CONVERTError
from convert.shell import ui

type Handler = Callable[[argparse.Namespace], None]
type Configure = Callable[["ShellParser"], None]


class CommandError(Exception):
    """The user typed something the shell cannot act on (bad flag, unknown command)."""


class ExitShell(Exception):
    """Raised by ``exit`` to leave the shell."""


class _HelpShown(Exception):
    """Raised after ``-h`` printed its text, to skip running the command."""


class ShellParser(argparse.ArgumentParser):
    """An argparse parser that reports problems as exceptions instead of exiting.

    ``add_argument`` additionally accepts ``completion=`` naming what the value is
    (``"path"``, ``"dir"``, ``"sheet"``, ``"sprite"``) so the completer can suggest it.
    """

    def add_argument(self, *args, completion: str | None = None, **kwargs):  # type: ignore[override]
        action = super().add_argument(*args, **kwargs)
        action.completion = completion  # type: ignore[attr-defined]
        return action

    def error(self, message: str) -> NoReturn:
        raise CommandError(f"{message}\n{self.format_usage().strip()}")

    def exit(self, status: int = 0, message: str | None = None) -> NoReturn:
        if message:
            print(message)
        raise _HelpShown


@dataclass
class Command:
    """A node in the command tree: either a group of sub commands or a runnable leaf."""

    name: str
    summary: str
    handler: Handler | None = None
    configure: Configure | None = None
    aliases: tuple[str, ...] = ()
    parent: Command | None = field(default=None, repr=False)
    children: dict[str, Command] = field(default_factory=dict)

    @property
    def path(self) -> str:
        """Full command words, for example ``"slice grid"``."""
        return self.name if self.parent is None or not self.parent.name else f"{self.parent.path} {self.name}"

    @property
    def is_group(self) -> bool:
        return bool(self.children)

    def find(self, word: str) -> Command | None:
        """Look up a direct child by name or alias."""
        if word in self.children:
            return self.children[word]
        for child in self.children.values():
            if word in child.aliases:
                return child
        return None

    def names(self) -> list[str]:
        """Names a user can type at this level, aliases included."""
        names: list[str] = []
        for child in self.children.values():
            names.append(child.name)
            names.extend(child.aliases)
        return names

    def add(
        self, name: str, summary: str, *, configure: Configure | None = None, aliases: Sequence[str] = ()
    ) -> Callable[[Handler], Command]:
        """Decorator that registers ``handler`` as sub command ``name`` of this node."""

        def register(handler: Handler) -> Command:
            command = Command(name, summary, handler, configure, tuple(aliases), parent=self)
            self.children[name] = command
            return command

        return register

    def group(self, name: str, summary: str) -> Command:
        """Create (or return) a main command that only holds sub commands."""
        if name not in self.children:
            self.children[name] = Command(name, summary, parent=self)
        return self.children[name]

    def build_parser(self) -> ShellParser:
        parser = ShellParser(prog=self.path, description=self.summary, add_help=True)
        if self.configure:
            self.configure(parser)
        return parser


@dataclass(frozen=True)
class ArgSpec:
    """What the completer needs to know about one argument of a leaf command."""

    flags: tuple[str, ...]
    metavar: str
    help: str
    completion: str | None
    choices: tuple[str, ...]
    takes_value: bool
    required: bool

    @property
    def is_positional(self) -> bool:
        return not self.flags


def describe_parser(parser: ShellParser) -> list[ArgSpec]:
    """List the arguments of ``parser`` (the ``-h`` flag excluded)."""
    specs: list[ArgSpec] = []
    for action in parser._actions:  # argparse offers no public way to enumerate actions
        if isinstance(action, argparse._HelpAction):
            continue
        flags = tuple(action.option_strings)
        specs.append(
            ArgSpec(
                flags=flags,
                metavar=str(action.metavar or action.dest).upper(),
                help=action.help or "",
                completion=getattr(action, "completion", None),
                choices=tuple(str(c) for c in (action.choices or ())),
                takes_value=action.nargs != 0,
                required=action.required if flags else action.nargs not in ("?", "*"),
            )
        )
    return specs


def split_line(line: str) -> list[str]:
    """Split a command line into words, keeping Windows backslashes intact.

    Double or single quotes group words that contain spaces and are removed.
    """
    lexer = shlex.shlex(line, posix=False)
    lexer.whitespace_split = True
    lexer.commenters = "#"
    try:
        words = list(lexer)
    except ValueError as error:
        raise CommandError(f"Cannot read the command line: {error}") from error
    return [word[1:-1] if len(word) >= 2 and word[0] == word[-1] and word[0] in "\"'" else word for word in words]


class Registry:
    """The root of the command tree plus the machinery to run lines against it."""

    def __init__(self) -> None:
        self.root = Command("", "convert")

    def group(self, name: str, summary: str) -> Command:
        return self.root.group(name, summary)

    def add(self, name: str, summary: str, **options) -> Callable[[Handler], Command]:
        """Register a top-level leaf command such as ``help`` or ``exit``."""
        return self.root.add(name, summary, **options)

    # -- lookup -------------------------------------------------------------------------------

    def resolve(self, words: Sequence[str]) -> tuple[Command, list[str]]:
        """Walk the tree along ``words``; return the node reached and the unused words."""
        node = self.root
        used = 0
        while used < len(words) and node.is_group:
            child = node.find(words[used])
            if child is None:
                break
            node = child
            used += 1
        rest = list(words[used:])
        if node.is_group and rest:
            raise CommandError(self._unknown(node, rest[0]))
        return node, rest

    @staticmethod
    def _unknown(node: Command, word: str) -> str:
        scope = f"'{node.path}' " if node.name else ""
        kind = "sub command" if node.name else "command"
        close = get_close_matches(word, node.names(), n=2, cutoff=0.6)
        message = f"Unknown {scope}{kind} '{word}'."
        if close:
            options = ", ".join(f"{node.path} {c}".strip() for c in close)
            message += f" Did you mean: {options}?"
        else:
            message += f" Type '{node.path} ' and press Tab to see the options." if node.name else " Type 'help'."
        return message

    # -- execution ----------------------------------------------------------------------------

    def execute(self, line: str) -> None:
        """Run one command line. Raises :class:`CommandError` or ``CONVERTError`` on failure."""
        words = split_line(line)
        if not words:
            return
        node, rest = self.resolve(words)
        if node.handler is None:
            self.show_group(node)
            return
        parser = node.build_parser()
        try:
            namespace = parser.parse_args(rest)
        except _HelpShown:
            return
        node.handler(namespace)

    def run(self, _session, line: str) -> bool:
        """Like :meth:`execute` but prints errors; return False if the command failed."""
        try:
            self.execute(line)
        except (CommandError, CONVERTError) as error:
            ui.error(str(error))
            return False
        return True

    def show_group(self, node: Command) -> None:
        """Print the sub commands of a main command (or all main commands for the root)."""
        if node.name:
            ui.heading(f"{node.name} - {node.summary}")
        rows = []
        for child in node.children.values():
            label = f"{node.path} {child.name}".strip()
            rows.append((label, child.summary))
        ui.table(("command", "what it does"), rows)
        if node.name:
            ui.info(f"\nDetails: help {node.name} <sub command>")
