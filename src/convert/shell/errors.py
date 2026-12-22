"""Exceptions raised by the convert library.

All of them derive from :class:`CONVERTError`, so the CLI can catch one type
and show a friendly message instead of a traceback.
"""

from __future__ import annotations


class CONVERTError(Exception):
    """Base class for every error raised on purpose by this package."""


class ConvertError(CONVERTError):
    """A document could not be converted."""
