"""Who may do what. The only place where access is decided."""

from __future__ import annotations

from dataclasses import dataclass

from .const import OWNER_COMMONS, UnknownAccess
from .models import Branch, Memory, Owner, OwnerKind, Source


@dataclass(frozen=True, slots=True)
class Speaker:
    """Who a request is for."""

    # None when nobody is identified
    person_id: str | None = None
    source: Source = Source.UNKNOWN
    confidence: float = 0.0
    # Whether the speaker may reach their own personal memories
    personal: bool = False

    @property
    def identified(self) -> bool:
        """Whether a person is recognised."""
        return self.person_id is not None


UNKNOWN = Speaker()


def _owns(speaker: Speaker, owner: Owner) -> bool:
    return speaker.personal and owner.person_id == speaker.person_id is not None


def can_read(speaker: Speaker, owner: Owner, unknown: UnknownAccess) -> bool:
    """Whether the speaker may see the tree of an owner."""
    if owner.detached:
        return False
    if owner.kind is OwnerKind.PERSON:
        return _owns(speaker, owner)
    if speaker.identified:
        return True
    return unknown is not UnknownAccess.CLOSED or owner.id == OWNER_COMMONS


def can_add(speaker: Speaker, owner: Owner, unknown: UnknownAccess) -> bool:
    """Whether the speaker may add memories and branches to a tree."""
    if not can_read(speaker, owner, unknown):
        return False
    return speaker.identified or unknown is UnknownAccess.READ_ADD


def can_change_memory(
    speaker: Speaker, owner: Owner, memory: Memory, unknown: UnknownAccess
) -> bool:
    """Whether the speaker may rewrite or delete a memory."""
    if not can_add(speaker, owner, unknown):
        return False
    return speaker.identified or memory.unverified


def can_change_branch(
    speaker: Speaker, owner: Owner, branch: Branch, unknown: UnknownAccess
) -> bool:
    """Whether the speaker may describe, rename, move or delete a branch."""
    return speaker.identified and can_add(speaker, owner, unknown)
