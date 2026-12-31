"""The whole permission matrix, case by case."""

from __future__ import annotations

import pytest

from custom_components.memory_tree.const import UnknownAccess
from custom_components.memory_tree.models import (
    Branch,
    Memory,
    Owner,
    OwnerKind,
    Source,
)
from custom_components.memory_tree.permissions import (
    UNKNOWN,
    Speaker,
    can_add,
    can_change_branch,
    can_change_memory,
    can_read,
)

ANNA = Speaker(person_id="anna", source=Source.ACCOUNT, confidence=1, personal=True)
# Recognised by voice in a conversation that others can read
HEARD = Speaker(person_id="anna", source=Source.VOICE, confidence=0.9, personal=False)

HERS = Owner(id="1", kind=OwnerKind.PERSON, name="Anna", person_id="anna")
HIS = Owner(id="2", kind=OwnerKind.PERSON, name="Ben", person_id="ben")
GONE = Owner(id="3", kind=OwnerKind.PERSON, name="Cy", detached=True)
HOME = Owner(id="home", kind=OwnerKind.SHARED, name="home")
COMMONS = Owner(id="commons", kind=OwnerKind.SHARED, name="commons")
OFFICE = Owner(id="4", kind=OwnerKind.SHARED, name="office")

CLOSED, READ, ADD = UnknownAccess.CLOSED, UnknownAccess.READ, UnknownAccess.READ_ADD

# speaker, owner, access of unknown speakers, read, add, change what others wrote
MATRIX = [
    *[(ANNA, HERS, access, True, True, True) for access in UnknownAccess],
    *[(ANNA, HIS, access, False, False, False) for access in UnknownAccess],
    *[(ANNA, GONE, access, False, False, False) for access in UnknownAccess],
    *[
        (ANNA, shared, access, True, True, True)
        for shared in (HOME, COMMONS, OFFICE)
        for access in UnknownAccess
    ],
    *[(HEARD, HERS, access, False, False, False) for access in UnknownAccess],
    *[(HEARD, HOME, access, True, True, True) for access in UnknownAccess],
    *[
        (UNKNOWN, person, access, False, False, False)
        for person in (HERS, HIS, GONE)
        for access in UnknownAccess
    ],
    (UNKNOWN, HOME, CLOSED, False, False, False),
    (UNKNOWN, OFFICE, CLOSED, False, False, False),
    (UNKNOWN, COMMONS, CLOSED, True, False, False),
    *[(UNKNOWN, o, READ, True, False, False) for o in (HOME, COMMONS, OFFICE)],
    *[(UNKNOWN, o, ADD, True, True, False) for o in (HOME, COMMONS, OFFICE)],
]


@pytest.mark.parametrize(
    ("speaker", "owner", "access", "read", "add", "change"), MATRIX
)
def test_matrix(
    speaker: Speaker,
    owner: Owner,
    access: UnknownAccess,
    read: bool,
    add: bool,
    change: bool,
) -> None:
    """Each speaker gets exactly what the design says."""
    memory = Memory(
        id="m",
        branch_id="b",
        text="x",
        source=Source.ACCOUNT,
        author="anna",
        created="",
        updated="",
    )
    branch = Branch(
        id="b", owner_id=owner.id, parent_id=None, name="x", description="x"
    )
    assert can_read(speaker, owner, access) is read
    assert can_add(speaker, owner, access) is add
    assert can_change_memory(speaker, owner, memory, access) is change
    assert can_change_branch(speaker, owner, branch, access) is change


@pytest.mark.parametrize("access", list(UnknownAccess))
def test_unknown_changes_only_the_unverified(access: UnknownAccess) -> None:
    """An unidentified speaker corrects what such a speaker added, nothing else."""
    memory = Memory(
        id="m",
        branch_id="b",
        text="x",
        source=Source.UNKNOWN,
        author=None,
        created="",
        updated="",
    )
    branch = Branch(
        id="b",
        owner_id="home",
        parent_id=None,
        name="x",
        description="x",
        unverified=True,
    )
    assert can_change_memory(UNKNOWN, HOME, memory, access) is (access is ADD)
    # Not even its own branch: renaming it would change what others wrote in it
    assert not can_change_branch(UNKNOWN, HOME, branch, access)
