"""Errors that the agent and the panel show to the user."""

from __future__ import annotations


class MemoryTreeError(Exception):
    """A request that cannot be done. The message is written for the model."""

    def __init__(self, code: str, message: str) -> None:
        """Keep a code for the panel, which translates it."""
        super().__init__(message)
        self.code = code


def not_found(what: str) -> MemoryTreeError:
    """Return the same error for missing and for forbidden things."""
    return MemoryTreeError("not_found", f"No such {what}.")


def forbidden(message: str) -> MemoryTreeError:
    """Return an error for something the speaker may see but not do."""
    return MemoryTreeError("forbidden", message)


def invalid(message: str) -> MemoryTreeError:
    """Return an error for a value that is not acceptable."""
    return MemoryTreeError("invalid", message)
