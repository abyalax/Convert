"""Command definitions. Each module exposes ``register(registry)``."""

from convert.shell.commands import convert, system
from convert.shell.registry import Registry

_MODULES = (system, convert)


def build_registry() -> Registry:
    """Create the full command tree used by the shell."""
    registry = Registry()
    for module in _MODULES:
        module.register(registry)
    return registry
