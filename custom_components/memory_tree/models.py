"""The stored objects."""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class OwnerKind(StrEnum):
    """Who a tree of memories belongs to."""

    PERSON = "person"
    SHARED = "shared"


class Source(StrEnum):
    """How the author of a memory was identified."""

    ACCOUNT = "account"
    VOICE = "voice"
    PANEL = "panel"
    # Nobody identified the author: the memory is unverified
    UNKNOWN = "unknown"


class Audience(StrEnum):
    """Who besides the usual readers of a tree may hear a memory.

    Only a signed-in person chooses it, in the panel: never an agent.
    """

    DEFAULT = "default"
    # Every person of the home, once identified
    HOUSEHOLD = "household"
    # Anybody, also a speaker nobody has identified
    EVERYONE = "everyone"


@dataclass(slots=True, kw_only=True)
class Owner:
    """The root of a tree of memories. Owners decide permissions."""

    id: str
    kind: OwnerKind
    name: str
    description: str = ""
    # The Home Assistant person, for person owners that are not detached
    person_id: str | None = None
    # The person was removed: nobody can read the tree until it is reassigned
    detached: bool = False


@dataclass(slots=True, kw_only=True)
class Branch:
    """A topic of a tree."""

    id: str
    owner_id: str
    parent_id: str | None
    name: str
    description: str
    notes: str = ""
    # Created by an unidentified speaker and not confirmed since
    unverified: bool = False


@dataclass(slots=True, kw_only=True)
class Memory:
    """One thing to remember."""

    id: str
    branch_id: str
    text: str
    source: Source
    # Person id of the author, when known
    author: str | None
    created: str
    updated: str
    pinned: bool = False
    # ISO date of the last day on which the memory is true
    expires: str | None = None
    audience: Audience = Audience.DEFAULT

    @property
    def unverified(self) -> bool:
        """Whether nobody identified the author."""
        return self.source is Source.UNKNOWN
