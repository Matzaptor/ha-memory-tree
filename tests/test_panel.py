"""The commands of the review panel, each as a signed-in user."""

from __future__ import annotations

from typing import Any

from custom_components.memory_tree.manager import Manager
from homeassistant.auth.models import User
from homeassistant.core import HomeAssistant
from pytest_homeassistant.typing import MockHAClientWebSocket, WebSocketGenerator

from .conftest import House, Setup, add_person, remove_person


async def _client(
    hass: HomeAssistant, hass_ws_client: WebSocketGenerator, user: User
) -> MockHAClientWebSocket:
    refresh = await hass.auth.async_create_refresh_token(user, "https://example.com/")
    return await hass_ws_client(hass, hass.auth.async_create_access_token(refresh))


async def _send(client: MockHAClientWebSocket, command: str, **data: Any) -> Any:
    await client.send_json_auto_id({"type": f"memory_tree/{command}", **data})
    response = await client.receive_json()
    if response["success"]:
        return response["result"]
    return response["error"]["code"]


def _owner(data: dict[str, Any], key: str) -> dict[str, Any]:
    owner: dict[str, Any] = next(o for o in data["owners"] if o["key"] == key)
    return owner


async def test_each_user_sees_their_own(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    house: House,
    setup: Setup,
) -> None:
    """The panel never returns the personal memories of somebody else."""
    await setup()
    anna = await _client(hass, hass_ws_client, house.anna)
    ben = await _client(hass, hass_ws_client, house.ben)

    mine = _owner(await _send(anna, "get"), "me")
    branch = await _send(
        anna, "branch/save", owner_id=mine["id"], name="diary", description="d"
    )
    memory = await _send(
        anna, "memory/save", branch_id=branch["id"], text="Secret", pinned=True
    )

    for command, data in (
        ("memory/save", {"branch_id": branch["id"], "text": "x"}),
        ("memory/delete", {"memory_id": memory["id"]}),
        ("memory/verify", {"memory_id": memory["id"]}),
        ("branch/delete", {"branch_id": branch["id"], "recursive": True}),
        ("branch/save", {"branch_id": branch["id"], "name": "x", "description": "d"}),
        ("branch/save", {"owner_id": mine["id"], "name": "x", "description": "d"}),
        ("owner/delete", {"owner_id": mine["id"]}),
    ):
        assert await _send(ben, command, **data) == "not_found", command

    seen = await _send(ben, "get")
    assert "Secret" not in str(seen)
    assert "diary" not in str(seen)
    assert "Secret" not in str(await _send(ben, "export"))
    exported = await _send(anna, "export")
    assert exported["version"] == 1
    assert _owner(exported, "me")["memories"][0]["text"] == "Secret"
    assert "editable" not in str(exported)


async def test_edit_and_move(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    house: House,
    setup: Setup,
) -> None:
    """A person corrects, moves, expires and deletes what is stored."""
    manager = await setup()
    anna = await _client(hass, hass_ws_client, house.anna)
    first = await _send(
        anna, "branch/save", owner_id="home", name="one", description="d"
    )
    second = await _send(
        anna,
        "branch/save",
        owner_id="home",
        parent_id=first["id"],
        name="two",
        description="d",
        notes="line one\nline two",
    )
    for twin in ("ONE", " Óne "):
        assert (
            await _send(
                anna, "branch/save", owner_id="home", name=twin, description="d"
            )
            == "invalid"
        )
    assert (
        await _send(
            anna,
            "branch/save",
            owner_id="commons",
            parent_id=first["id"],
            name="x",
            description="d",
        )
        == "invalid"
    )
    await _send(anna, "branch/save", branch_id=first["id"], name="1", description="e")

    memory = await _send(
        anna,
        "memory/save",
        branch_id=first["id"],
        text="Old",
        expires="2999-12-31",
    )
    await _send(
        anna,
        "memory/save",
        branch_id=second["id"],
        memory_id=memory["id"],
        text="New",
        pinned=True,
        expires=None,
    )
    stored = manager.memories[memory["id"]]
    assert (stored.text, stored.branch_id, stored.expires, stored.pinned) == (
        "New",
        second["id"],
        None,
        True,
    )
    assert stored.source == "panel"

    assert await _send(anna, "branch/delete", branch_id=first["id"]) == "invalid"
    assert (
        await _send(anna, "branch/delete", branch_id=first["id"], recursive=True)
        is None
    )
    assert not manager.memories
    assert not manager.branches


async def test_secrets_and_shared_spaces(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    house: House,
    setup: Setup,
) -> None:
    """The panel refuses what the agent refuses, and manages shared trees."""
    await setup()
    anna = await _client(hass, hass_ws_client, house.anna)
    branch = await _send(
        anna, "branch/save", owner_id="home", name="x", description="d"
    )
    assert (
        await _send(anna, "memory/save", branch_id=branch["id"], text="PIN 123456")
        == "sensitive"
    )
    space = await _send(anna, "owner/add", name="Garden club", description="Plants")
    owner = _owner(await _send(anna, "get"), "garden_club")
    assert owner["deletable"]
    for name in ("Garden Club", "me", "home"):
        assert await _send(anna, "owner/add", name=name, description="d") == "invalid"
    assert await _send(anna, "owner/delete", owner_id="home") == "forbidden"
    await _send(
        anna, "branch/save", owner_id=space["id"], name="roses", description="d"
    )
    assert await _send(anna, "owner/delete", owner_id=space["id"]) == "invalid"
    roses = _owner(await _send(anna, "get"), "garden_club")["branches"][0]
    await _send(anna, "branch/delete", branch_id=roses["id"])
    assert await _send(anna, "owner/delete", owner_id=space["id"]) is None


async def test_unidentified_user(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    house: House,
    setup: Setup,
) -> None:
    """An account without a person is treated as unknown in the panel too."""
    manager: Manager = await setup(unknown_access="read_add")
    anna = await _client(hass, hass_ws_client, house.anna)
    branch = await _send(
        anna, "branch/save", owner_id="home", name="x", description="d"
    )
    hers = await _send(anna, "memory/save", branch_id=branch["id"], text="Hers")

    tablet = await _client(hass, hass_ws_client, house.tablet)
    seen = await _send(tablet, "get")
    assert seen["identified"] is False
    assert "detached" not in seen
    assert [o["key"] for o in seen["owners"]] == ["home", "commons"]
    home = _owner(seen, "home")
    assert home["addable"]
    assert not home["memories"][0]["editable"]
    assert not home["branches"][0]["editable"]
    assert await _send(tablet, "memory/delete", memory_id=hers["id"]) == "forbidden"
    assert await _send(tablet, "owner/add", name="n", description="d") == "forbidden"

    added = await _send(tablet, "memory/save", branch_id=branch["id"], text="Theirs")
    assert manager.memories[added["id"]].unverified
    assert await _send(tablet, "memory/verify", memory_id=added["id"]) == "forbidden"
    await _send(anna, "memory/verify", memory_id=added["id"])
    assert not manager.memories[added["id"]].unverified


async def test_detached_trees(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    house: House,
    setup: Setup,
) -> None:
    """Only an administrator handles the tree of a removed person, without reading it."""
    manager: Manager = await setup()
    ben = await _client(hass, hass_ws_client, house.ben)
    mine = _owner(await _send(ben, "get"), "me")
    branch = await _send(
        ben, "branch/save", owner_id=mine["id"], name="work", description="d"
    )
    await _send(ben, "memory/save", branch_id=branch["id"], text="Private to Ben")

    await remove_person(hass, "ben")
    # The same name again gets the same person id, not the old memories
    assert await add_person(hass, "Ben", house.ben.id) == "ben"
    fresh = _owner(await _send(ben, "get"), "me")
    assert fresh["id"] != mine["id"]
    assert not fresh["memories"]

    anna = await _client(hass, hass_ws_client, house.anna)
    seen = await _send(anna, "get")
    assert seen["detached"] == [{"id": mine["id"], "name": "Ben", "memories": 1}]
    assert "Private to Ben" not in str(seen)
    assert {p["id"] for p in seen["persons"]} == {"anna", "ben"}
    assert await _send(anna, "memory/delete", memory_id="000000") == "not_found"

    for command, data in (
        ("detached/delete", {"owner_id": mine["id"]}),
        ("detached/attach", {"owner_id": mine["id"], "person_id": "ben"}),
    ):
        assert await _send(ben, command, **data) == "unauthorized"
    assert (
        await _send(anna, "detached/attach", owner_id=mine["id"], person_id="nobody")
        == "invalid"
    )
    assert await _send(anna, "detached/delete", owner_id="home") == "not_found"

    # A topic with the same name already exists in the new tree
    await _send(ben, "branch/save", owner_id=fresh["id"], name="work", description="d")
    await _send(anna, "detached/attach", owner_id=mine["id"], person_id="ben")
    merged = _owner(await _send(ben, "get"), "me")
    assert sorted(b["name"] for b in merged["branches"]) == ["work", "work (2)"]
    assert merged["memories"][0]["text"] == "Private to Ben"
    assert mine["id"] not in manager.owners


async def test_detached_attach_to_new_person_and_delete(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    house: House,
    setup: Setup,
) -> None:
    """A detached tree goes to another person, or goes away with its content."""
    manager: Manager = await setup()
    ben = await _client(hass, hass_ws_client, house.ben)
    anna = await _client(hass, hass_ws_client, house.anna)
    mine = _owner(await _send(ben, "get"), "me")
    branch = await _send(
        ben, "branch/save", owner_id=mine["id"], name="work", description="d"
    )
    await _send(ben, "memory/save", branch_id=branch["id"], text="Kept")
    await remove_person(hass, "ben")

    carl = await add_person(hass, "Carl")
    await _send(anna, "detached/attach", owner_id=mine["id"], person_id=carl)
    assert manager.owners[mine["id"]].person_id == carl

    await remove_person(hass, carl)
    await _send(anna, "detached/delete", owner_id=mine["id"])
    assert not manager.memories
    assert not manager.branches
    assert mine["id"] not in manager.owners


async def test_updates_are_announced(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    house: House,
    setup: Setup,
) -> None:
    """The panel is told to reload, without receiving any content."""
    await setup()
    anna = await _client(hass, hass_ws_client, house.anna)
    await _send(anna, "get")
    watcher = await _client(hass, hass_ws_client, house.ben)
    await watcher.send_json_auto_id({"type": "memory_tree/subscribe"})
    assert (await watcher.receive_json())["success"]
    await _send(anna, "owner/add", name="n", description="Secret description")
    assert (await watcher.receive_json())["event"] == {}


async def test_not_loaded(
    hass: HomeAssistant,
    hass_ws_client: WebSocketGenerator,
    house: House,
    setup: Setup,
) -> None:
    """The commands stay registered and say that nothing is loaded."""
    await setup()
    entry = hass.config_entries.async_entries("memory_tree")[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    anna = await _client(hass, hass_ws_client, house.anna)
    assert await _send(anna, "get") == "not_loaded"
    assert await _send(anna, "subscribe") == "not_loaded"
