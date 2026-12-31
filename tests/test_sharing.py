"""Sharing single memories: who hears them, and that only a person can decide it."""

from __future__ import annotations

from typing import Any

import pytest

from custom_components.memory_tree.const import UnknownAccess
from custom_components.memory_tree.errors import MemoryTreeError
from custom_components.memory_tree.manager import Manager
from custom_components.memory_tree.models import (
    Audience,
    Memory,
    Owner,
    OwnerKind,
    Source,
)
from custom_components.memory_tree.permissions import (
    UNKNOWN,
    Speaker,
    audiences,
    can_change_memory,
    can_read_memory,
)
from homeassistant.core import HomeAssistant
from pytest_homeassistant.typing import MockHAClientWebSocket, WebSocketGenerator

from .conftest import (
    House,
    Setup,
    add_person,
    assist,
    call,
    context,
    remove_person,
    tool_names,
)
from .test_panel import _client, _owner, _send

ANNA = Speaker(person_id="anna", source=Source.ACCOUNT, confidence=1, personal=True)
ANNA_PANEL = Speaker(person_id="anna", source=Source.PANEL, confidence=1, personal=True)
BEN = Speaker(person_id="ben", source=Source.ACCOUNT, confidence=1, personal=True)
CLOSED = UnknownAccess.CLOSED


def _audience_of(manager: Manager, memory_id: str) -> Audience:
    return manager.memories[memory_id].audience


def _memory(audience: Audience) -> Memory:
    return Memory(
        id="m",
        branch_id="b",
        text="t",
        source=Source.PANEL,
        author="anna",
        created="",
        updated="",
        audience=audience,
    )


@pytest.mark.parametrize(
    ("audience", "ben", "nobody"),
    [
        (Audience.DEFAULT, False, False),
        (Audience.HOUSEHOLD, True, False),
        (Audience.EVERYONE, True, True),
    ],
)
def test_who_hears(audience: Audience, ben: bool, nobody: bool) -> None:
    """Sharing opens reading only, and never the tree of a removed person."""
    hers = Owner(id="1", kind=OwnerKind.PERSON, name="Anna", person_id="anna")
    gone = Owner(id="3", kind=OwnerKind.PERSON, name="Cy", detached=True)
    memory = _memory(audience)
    assert can_read_memory(ANNA, hers, memory, CLOSED)
    assert can_read_memory(BEN, hers, memory, CLOSED) is ben
    assert can_read_memory(UNKNOWN, hers, memory, CLOSED) is nobody
    assert not can_read_memory(BEN, gone, memory, CLOSED)
    assert not can_change_memory(BEN, hers, memory, CLOSED)
    assert not can_change_memory(UNKNOWN, hers, memory, CLOSED)


def test_who_may_share() -> None:
    """Only a signed-in person in the panel, for a tree they write."""
    hers = Owner(id="1", kind=OwnerKind.PERSON, name="Anna", person_id="anna")
    home = Owner(id="home", kind=OwnerKind.SHARED, name="home")
    commons = Owner(id="commons", kind=OwnerKind.SHARED, name="commons")
    both = (Audience.HOUSEHOLD, Audience.EVERYONE)
    assert audiences(ANNA_PANEL, hers, CLOSED) == both
    assert audiences(ANNA_PANEL, home, CLOSED) == (Audience.EVERYONE,)
    assert audiences(ANNA_PANEL, commons, CLOSED) == ()
    for owner in (hers, home):
        assert audiences(ANNA, owner, CLOSED) == ()
        assert audiences(UNKNOWN, owner, UnknownAccess.READ_ADD) == ()
    ben_panel = Speaker(
        person_id="ben", source=Source.PANEL, confidence=1, personal=True
    )
    assert audiences(ben_panel, hers, CLOSED) == ()


async def _anna_saves(anna: MockHAClientWebSocket) -> dict[str, str]:
    """Anna writes private facts in her panel, and returns their ids."""
    mine = _owner(await _send(anna, "get"), "me")
    health = await _send(
        anna,
        "branch/save",
        owner_id=mine["id"],
        name="health",
        description="Anna health matters",
        notes="Secret note",
    )
    diary = await _send(
        anna, "branch/save", owner_id=mine["id"], name="diary", description="d"
    )
    ids = {"health": health["id"], "diary": diary["id"]}
    for key, branch, text in (
        ("nuts", health, "Anna is allergic to nuts"),
        ("doctor", health, "Anna sees a doctor on Monday"),
        ("thought", diary, "Anna dislikes her job"),
    ):
        saved = await _send(anna, "memory/save", branch_id=branch["id"], text=text)
        ids[key] = saved["id"]
    return ids


async def _share(
    anna: MockHAClientWebSocket, ids: dict[str, str], audience: str, **extra: Any
) -> None:
    result = await _send(
        anna,
        "memory/save",
        branch_id=ids["health"],
        memory_id=ids["nuts"],
        text="Anna is allergic to nuts",
        audience=audience,
        **extra,
    )
    assert result == {"id": ids["nuts"]}


async def test_shared_with_the_household(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    house: House,
    setup: Setup,
) -> None:
    """Another person hears the shared memory and nothing around it."""
    await setup()
    anna = await _client(hass, hass_ws_client, house.anna)
    ids = await _anna_saves(anna)
    before = await assist(hass, context(house.ben))
    assert "anna/" not in before.api_prompt

    await _share(anna, ids, "household", pinned=True)

    ben = await assist(hass, context(house.ben))
    assert "anna/ - only what was shared, read only\n  anna/health" in ben.api_prompt
    assert f"[{ids['nuts']}] anna/health: Anna is allergic to nuts" in ben.api_prompt
    assert "diary" not in ben.api_prompt
    assert "health matters" not in ben.api_prompt

    trees = (await call(ben, "browse"))["trees"]
    theirs = next(t for t in trees if t["path"] == "anna")
    assert theirs == {
        "path": "anna",
        "read_only": True,
        "topics": [{"path": "anna/health", "memories": 1}],
    }
    assert trees[-1] == theirs
    assert (await call(ben, "browse", path="anna"))["topics"] == theirs["topics"]
    topic = await call(ben, "browse", path="anna/health")
    assert topic == {
        "path": "anna/health",
        "topics": [],
        "memories": [
            {
                "id": ids["nuts"],
                "text": "Anna is allergic to nuts",
                "pinned": True,
                "shared_with": "household",
            }
        ],
    }
    found = await call(ben, "search", query="Anna allergic doctor job")
    assert [r["id"] for r in found["results"]] == [ids["nuts"]]
    assert (await call(ben, "search", query="matters"))["results"] == []

    # Reading is all that sharing gives, and hidden topics look like missing ones
    assert "No such" in (await call(ben, "browse", path="anna/diary"))["error"]
    for tool, args in (
        ("remember", {"path": "anna/health", "text": "x"}),
        ("remember", {"path": "anna/diary", "text": "x", "description": "d"}),
        ("remember", {"path": "me/a", "text": "x", "replaces": ids["nuts"]}),
        ("forget", {"id": ids["nuts"]}),
        ("organize", {"path": "anna/health", "description": "mine"}),
        ("organize", {"path": "anna/health", "delete": True}),
    ):
        assert "error" in await call(ben, tool, **args), (tool, args)
    assert "No such" in (await call(ben, "forget", id=ids["thought"]))["error"]

    panel = await _client(hass, hass_ws_client, house.ben)
    seen = _owner(await _send(panel, "get"), "anna")
    assert seen["shared_only"]
    assert seen["audiences"] == []
    assert not seen["addable"]
    assert seen["description"] == ""
    assert [(b["name"], b["description"], b["notes"]) for b in seen["branches"]] == [
        ("health", "", "")
    ]
    assert [(m["text"], m["editable"]) for m in seen["memories"]] == [
        ("Anna is allergic to nuts", False)
    ]
    exported = str(await _send(panel, "export"))
    assert "allergic" in exported
    assert "doctor" not in exported
    assert "Secret note" not in exported
    assert "audiences" not in exported


async def test_unidentified_speakers(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    house: House,
    setup: Setup,
) -> None:
    """A voice nobody recognises hears only what is shared with everyone."""
    await setup()
    anna = await _client(hass, hass_ws_client, house.anna)
    ids = await _anna_saves(anna)
    await _share(anna, ids, "household")
    voice = await assist(hass, context(device_id=house.satellite))
    assert "allergic" not in str(await call(voice, "search", query="allergic nuts"))
    assert "anna" not in voice.api_prompt

    await _share(anna, ids, "everyone")
    voice = await assist(hass, context(device_id=house.satellite))
    assert "anna/ - only what was shared, read only" in voice.api_prompt
    assert "persons of this home" not in voice.api_prompt
    assert "remember" not in tool_names(voice)
    found = await call(voice, "search", query="allergic nuts")
    assert [r["text"] for r in found["results"]] == ["Anna is allergic to nuts"]

    # A household memory reaches them the same way, one at a time
    home = _owner(await _send(anna, "get"), "home")
    bins = await _send(
        anna, "branch/save", owner_id=home["id"], name="bins", description="d"
    )
    await _send(
        anna,
        "memory/save",
        branch_id=bins["id"],
        text="Plastic on Friday",
        audience="everyone",
    )
    await _send(anna, "memory/save", branch_id=bins["id"], text="Paper on Monday")
    voice = await assist(hass, context(device_id=house.satellite))
    assert "  home/bins\n" in f"{voice.api_prompt}\n"
    assert [
        m["text"] for m in (await call(voice, "browse", path="home/bins"))["memories"]
    ] == ["Plastic on Friday"]


async def test_only_a_person_shares(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """No agent opens a memory, and a new text is not shared by the old consent."""
    manager = await setup()
    api = await assist(hass, context(house.anna))
    saved = (await call(api, "remember", path="me/a", text="Old", description="d"))[
        "saved"
    ]
    memory = manager.memories[saved]
    owner = manager.person_owner("anna")
    assert owner is not None
    with pytest.raises(MemoryTreeError, match="signed-in person"):
        manager.update_memory(ANNA, memory, audience=Audience.EVERYONE)
    with pytest.raises(MemoryTreeError, match="signed-in person"):
        manager.add_memory(
            ANNA,
            owner,
            manager.branches[memory.branch_id],
            [],
            "Other",
            audience=Audience.HOUSEHOLD,
        )

    manager.update_memory(ANNA_PANEL, memory, audience=Audience.HOUSEHOLD)
    # Pinning is not a new text
    result = await call(api, "remember", path="me/a", text="Old", replaces=saved)
    assert _audience_of(manager, saved) is Audience.HOUSEHOLD
    assert "sharing_ended" not in result
    result = await call(api, "remember", path="me/a", text="New", replaces=saved)
    assert _audience_of(manager, saved) is Audience.DEFAULT
    assert "Memory panel" in result["sharing_ended"]

    # The person can correct their own text and it stays shared
    manager.update_memory(ANNA_PANEL, memory, audience=Audience.HOUSEHOLD)
    manager.update_memory(ANNA_PANEL, memory, text="Newer")
    assert _audience_of(manager, saved) is Audience.HOUSEHOLD

    # Moved to another tree, by anyone, it starts again as not shared
    manager.remember(ANNA, "home/b", "Newer", replaces=saved, description="d")
    assert _audience_of(manager, saved) is Audience.DEFAULT
    manager.update_memory(ANNA_PANEL, memory, audience=Audience.HOUSEHOLD)
    assert _audience_of(manager, saved) is Audience.DEFAULT, (
        "a household tree has no such level"
    )
    manager.update_memory(ANNA_PANEL, memory, audience=Audience.EVERYONE)
    await call(api, "organize", path="home/b", move_to="me")
    assert _audience_of(manager, saved) is Audience.DEFAULT


async def test_stored_and_removed_persons(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    house: House,
    setup: Setup,
) -> None:
    """Sharing survives a restart and ends with the person who chose it."""
    manager = await setup()
    owner = manager.ensure_person_owner("anna", "Anna")
    shared = manager.add_memory(
        ANNA_PANEL,
        owner,
        None,
        ["a"],
        "Shared",
        description="d",
        audience=Audience.EVERYONE,
    )
    manager.add_memory(ANNA, owner, manager.branches[shared.branch_id], [], "Private")
    house_fact = manager.add_memory(
        ANNA_PANEL,
        manager.owners["home"],
        None,
        ["bins"],
        "Plastic on Friday",
        description="d",
        audience=Audience.EVERYONE,
    )
    await manager.async_flush()
    stored = hass_storage["memory_tree.data"]["data"]["memories"]
    assert [m.get("audience") for m in stored] == ["everyone", None, "everyone"]
    entry = hass.config_entries.async_entries("memory_tree")[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    manager = entry.runtime_data
    assert manager.memories[shared.id].audience is Audience.EVERYONE

    await remove_person(hass, "anna")
    assert manager.search(UNKNOWN, "Shared") == [], "the tree is detached"
    carl = await add_person(hass, "Carl")
    (detached, _), *_ = manager.detached()
    manager.attach_detached(detached.id, carl, "Carl")
    assert manager.memories[shared.id].audience is Audience.DEFAULT
    assert manager.memories[house_fact.id].audience is Audience.EVERYONE


async def test_names_that_collide(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """A shared space with the name of a person does not hide their shared memories."""
    manager: Manager = await setup()
    manager.ensure_person_owner("anna", "Anna")
    manager.add_shared(ANNA_PANEL, "Anna", "A holiday house")
    owner = manager.person_owner("anna")
    assert owner is not None
    memory = manager.add_memory(
        ANNA_PANEL,
        owner,
        None,
        ["a"],
        "Shared",
        description="d",
        audience=Audience.HOUSEHOLD,
    )
    path = manager.path(manager.branches[memory.branch_id], BEN)
    assert path == f"anna_{owner.id[:4]}/a"
    assert manager.resolve(BEN, path)[1] is manager.branches[memory.branch_id]
    assert manager.path(manager.branches[memory.branch_id], ANNA) == "me/a"
