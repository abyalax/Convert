"""Tab completion and live suggestions for the interactive shell."""

from __future__ import annotations

import contextlib
import shlex
from collections.abc import Iterable, Iterator

from convert.shell.registry import ArgSpec, Command, Registry, describe_parser
from prompt_toolkit.completion import CompleteEvent, Completer, Completion, PathCompleter
from prompt_toolkit.document import Document


def split_for_completion(text: str) -> tuple[list[str], str]:
    """Split text typed so far into finished words and the word being typed.

    ``"slice gr"`` gives ``(["slice"], "gr")`` and ``"slice "`` gives ``(["slice"], "")``.
    """
    lexer = shlex.shlex(text, posix=False)
    lexer.whitespace_split = True
    words: list[str] = []
    with contextlib.suppress(ValueError):  # unbalanced quote: ignore what could not be read
        words = list(lexer)
    if not words or text[-1:].isspace():
        return words, ""
    return words[:-1], words[-1]


class ShellCompleter(Completer):
    """Suggest commands, sub commands, flags and values (files, choices)."""

    def __init__(self, registry: Registry) -> None:
        self._registry = registry
        self._paths = PathCompleter(expanduser=True)

    def get_completions(self, document: Document, complete_event: CompleteEvent) -> Iterator[Completion]:
        words, current = split_for_completion(document.text_before_cursor)

        node = self._registry.root
        used = 0
        while used < len(words) and node.is_group:
            child = node.find(words[used])
            if child is None:
                return
            node = child
            used += 1
        arguments = words[used:]

        if node.is_group:
            if arguments:
                return
            yield from self._names(node, current)
            return
        yield from self._arguments(node, arguments, current, complete_event)

    # -- command names ------------------------------------------------------------------------

    @staticmethod
    def _names(node: Command, current: str) -> Iterator[Completion]:
        for child in node.children.values():
            if child.name.startswith(current):
                yield Completion(child.name, -len(current), display_meta=child.summary)

    # -- flags and values ---------------------------------------------------------------------

    def _arguments(self, node: Command, typed: list[str], current: str, event: CompleteEvent) -> Iterator[Completion]:
        specs = describe_parser(node.build_parser())
        pending, positional_index = _scan(specs, typed)

        if pending is not None:
            yield from self._values(pending, current, event)
            return

        if current.startswith("-"):
            yield from _flags(specs, typed, current)
            return

        positionals = [s for s in specs if s.is_positional]
        if positionals:
            spec = positionals[min(positional_index, len(positionals) - 1)]
            multi = positional_index >= len(positionals)
            if not multi or spec.takes_value:
                values = list(self._values(spec, current, event))
                if values:
                    yield from values
                    return
        if current == "":
            yield from _flags(specs, typed, current)

    def _values(self, spec: ArgSpec, current: str, event: CompleteEvent) -> Iterator[Completion]:
        if spec.choices:
            yield from _filter(spec.choices, current, meta=spec.metavar)
        elif spec.completion in ("path", "dir"):
            bare = current.lstrip("\"'")
            for completion in self._paths.get_completions(Document(bare), event):
                yield Completion(completion.text, completion.start_position, display=completion.display)


def _scan(specs: list[ArgSpec], typed: list[str]) -> tuple[ArgSpec | None, int]:
    """Work out which argument the cursor is on.

    Returns the flag still waiting for its value (if any) and how many positional
    arguments are already filled.
    """
    by_flag = {flag: spec for spec in specs for flag in spec.flags}
    positional = 0
    pending: ArgSpec | None = None
    for word in typed:
        if pending is not None:
            pending = None
            continue
        spec = by_flag.get(word)
        if spec is not None:
            pending = spec if spec.takes_value else None
        elif not word.startswith("-"):
            positional += 1
    return pending, positional


def _flags(specs: list[ArgSpec], typed: list[str], current: str) -> Iterator[Completion]:
    used = set(typed)
    for spec in specs:
        for flag in spec.flags:
            if flag.startswith(current) and flag not in used and flag.startswith("--"):
                meta = spec.help.split(".")[0] if spec.help else spec.metavar
                yield Completion(flag, -len(current), display_meta=meta)


def _filter(options: Iterable[str], current: str, *, meta: str = "") -> Iterator[Completion]:
    for option in options:
        if option.startswith(current):
            yield Completion(option, -len(current), display_meta=meta)


def usage_hint(registry: Registry, text: str) -> str:
    """One-line help for the command being typed, shown in the bottom toolbar."""
    words, current = split_for_completion(text)
    if not words and not current:
        return "Type a command, or press Tab to see them. 'help' lists everything."

    node = registry.root
    used = 0
    while used < len(words) and node.is_group:
        child = node.find(words[used])
        if child is None:
            return f"Unknown command '{words[used]}'. Press Tab for suggestions."
        node = child
        used += 1

    if node.is_group and current:
        exact = node.find(current)
        if exact is not None:
            node = exact
        else:
            matches = [c for c in node.children.values() if c.name.startswith(current)]
            if not matches:
                return f"Unknown command '{current}'. Press Tab for suggestions."
            return "   ".join(f"{c.name}: {c.summary}" for c in matches)

    if node.is_group:
        options = " | ".join(node.children)
        label = f"{node.name}: " if node.name else ""
        return f"{label}{node.summary}  ->  {options}" if node.name else options
    return node.build_parser().format_usage().replace("usage: ", "").strip().replace("\n", " ")
