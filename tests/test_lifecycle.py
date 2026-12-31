"""Setup, options, storage, persons and limits."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from freezegun.api import FrozenDateTimeFactory
import pytest

from custom_components.memory_tree import manager as manager_module
from custom_components.memory_tree.const import DOMAIN
from custom_components.memory_tree.diagnostics import async_get_config_entry_diagnostics
from custom_components.memory_tree.errors import MemoryTreeError
from custom_components.memory_tree.manager import Manager
from custom_components.memory_tree.models import Source
from custom_components.memory_tree.permissions import UNKNOWN, Speaker
from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.util import dt as dt_util
from pytest_homeassistant.common import async_fire_time_changed

from .conftest import House, Setup, add_person, remove_person

ANNA = Speaker(person_id="anna", source=Source.ACCOUNT, confidence=1, personal=True)


def _remember(manager: Manager, path: str, text: str, **kwargs: Any) -> str:
    kwargs.setdefault("description", "d")
    manager.ensure_person_owner("anna", "Anna")
    return manager.remember(ANNA, path, text, **kwargs).id


def _code(manager: Manager, speaker: Speaker, path: str, text: str) -> str:
    try:
        manager.remember(speaker, path, text, description="d")
    except MemoryTreeError as err:
        return err.code
    return "saved"


async def test_config_and_options_flow(hass: HomeAssistant, house: House) -> None:
    """Everything is chosen in the UI, closed by default."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    schema = result["data_schema"]
    assert schema is not None
    assert schema({}) == {
        "unknown_access": "closed",
        "trust_voice": False,
        "shared_users": [],
        "shared_devices": [],
    }
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"unknown_access": "read", "trust_voice": False}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    entry = result["result"]
    assert entry.runtime_data.settings.unknown_access == "read"

    again = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert again["type"] is FlowResultType.ABORT

    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        {
            "unknown_access": "read_add",
            "trust_voice": True,
            "shared_users": [house.ben.id],
            "shared_devices": [house.phone],
        },
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    await hass.async_block_till_done()
    settings = entry.runtime_data.settings
    assert settings.unknown_access == "read_add"
    assert settings.trust_voice
    assert settings.shared_users == {house.ben.id}
    assert settings.shared_devices == {house.phone}


async def test_panel(hass: HomeAssistant, house: House, setup: Setup) -> None:
    """The panel is there for every user, in the language of the house."""
    hass.config.language = "it"
    await setup()
    panel = hass.data["frontend_panels"]["memory-tree"]
    assert panel.sidebar_title == "Memoria"
    assert panel.require_admin is False
    assert "memory-tree-panel.js?v=" in panel.config["_panel_custom"]["module_url"]
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert "memory-tree" not in hass.data["frontend_panels"]


async def test_stored_across_restarts(
    hass: HomeAssistant,
    hass_storage: dict[str, Any],
    house: House,
    setup: Setup,
) -> None:
    """What is saved is read back, and removing the integration deletes it."""
    manager = await setup()
    memory_id = _remember(manager, "me/a", "Kept", pinned=True)
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    stored = hass_storage["memory_tree.data"]["data"]
    assert stored["memories"][0]["text"] == "Kept"

    assert await hass.config_entries.async_setup(entry.entry_id)
    loaded: Manager = entry.runtime_data
    assert loaded.memories[memory_id].source is Source.ACCOUNT
    branch = loaded.branches[loaded.memories[memory_id].branch_id]
    assert loaded.path(branch, ANNA) == "me/a"

    assert await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert "memory_tree.data" not in hass_storage


async def test_persons(hass: HomeAssistant, house: House, setup: Setup) -> None:
    """Renaming keeps the tree, removing detaches it, an empty one disappears."""
    manager = await setup()
    _remember(manager, "me/a", "Hers")
    owner = manager.person_owner("anna")
    assert owner is not None
    await hass.data["person"].storage_collection.async_update_item(
        "anna", {"name": "Annie"}
    )
    await hass.async_block_till_done()
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_reload(entry.entry_id)
    manager = entry.runtime_data
    assert manager.owners[owner.id].name == "Annie"

    manager.ensure_person_owner("ben", "Ben")
    await remove_person(hass, "ben")
    assert manager.person_owner("ben") is None
    assert not manager.detached()

    await remove_person(hass, "anna")
    assert manager.owners[owner.id].detached
    assert manager.detached() == [(manager.owners[owner.id], 1)]


async def test_person_removed_while_not_loaded(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """The next start detaches the trees of persons deleted in the meantime."""
    manager = await setup()
    _remember(manager, "me/a", "Hers")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    await remove_person(hass, "anna")
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert [o.name for o, _ in entry.runtime_data.detached()] == ["Anna"]


async def test_other_entities_do_not_detach(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """Only the removal of a person matters."""
    manager = await setup()
    _remember(manager, "me/a", "Hers")
    await add_person(hass, "Carl")
    from homeassistant.helpers import entity_registry as er

    registry = er.async_get(hass)
    other = registry.async_get_or_create("light", "test", "lamp")
    registry.async_remove(other.entity_id)
    await hass.async_block_till_done()
    assert not manager.detached()


async def test_expiry(
    hass: HomeAssistant,
    house: House,
    setup: Setup,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A temporary fact stops being told, and is deleted a month later."""
    freezer.move_to("2027-03-01 12:00:00+00:00")
    manager = await setup()
    memory_id = _remember(manager, "home/a", "Guests", expires="2027-03-02")
    branch_id = manager.memories[memory_id].branch_id
    assert manager.memories_in(branch_id)

    freezer.move_to("2027-03-10 12:00:00+00:00")
    assert not manager.memories_in(branch_id)
    assert manager.memories_in(branch_id, expired=True)
    assert not manager.search(ANNA, "Guests")
    # An expired fact does not stand in the way of saying it again
    assert _code(manager, ANNA, "home/a", "Guests") == "saved"

    freezer.move_to("2027-05-01 03:00:00+00:00")
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(days=1), True)
    freezer.tick(timedelta(days=1))
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert memory_id not in manager.memories


async def test_purge_on_load(
    hass: HomeAssistant,
    house: House,
    setup: Setup,
    freezer: FrozenDateTimeFactory,
) -> None:
    """A restart also deletes what expired long ago."""
    freezer.move_to("2027-03-01 12:00:00+00:00")
    manager = await setup()
    memory_id = _remember(manager, "home/a", "Guests", expires="2027-03-02")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    assert await hass.config_entries.async_unload(entry.entry_id)
    freezer.move_to("2027-05-01 12:00:00+00:00")
    assert await hass.config_entries.async_setup(entry.entry_id)
    assert memory_id not in entry.runtime_data.memories


async def test_limits(
    hass: HomeAssistant,
    house: House,
    setup: Setup,
    monkeypatch: pytest.MonkeyPatch,
    freezer: FrozenDateTimeFactory,
) -> None:
    """Size, depth, rate and number limits hold, and nothing is half written."""
    manager = await setup(unknown_access="read_add")
    assert _code(manager, ANNA, "home/a/b/c/d/e", "x") == "invalid"
    assert _code(manager, ANNA, "home/a", "x" * 501) == "invalid"
    assert _code(manager, ANNA, "home/a", "   ") == "invalid"
    assert _code(manager, ANNA, "home/!!", "x") == "invalid"
    assert _code(manager, ANNA, "home/a/PIN 12345", "x") == "sensitive"
    assert not manager.branches

    assert _code(manager, ANNA, "home/a/b/c/d", "x") == "saved"
    with pytest.raises(MemoryTreeError, match="notes are longer"):
        manager.organize(ANNA, "home/a", notes="x" * 1001)
    with pytest.raises(MemoryTreeError, match="inside itself"):
        manager.organize(ANNA, "home/a", move_to="home/a/b")
    manager.organize(ANNA, "home/z", description="d")
    with pytest.raises(MemoryTreeError, match="at most 4"):
        manager.organize(ANNA, "home/a", move_to="home/z")
    with pytest.raises(MemoryTreeError, match="already a branch"):
        manager.organize(ANNA, "home/z", name="a")
    with pytest.raises(MemoryTreeError, match="No such"):
        manager.organize(ANNA, "home/missing", delete=True)
    with pytest.raises(MemoryTreeError, match="path is empty"):
        manager.organize(ANNA, "/")
    branch = manager.resolve(ANNA, "home/z")[1]
    assert branch is not None
    with pytest.raises(MemoryTreeError, match="already exists"):
        manager.create_branch(ANNA, manager.owners["home"], branch, [], "d")

    for number in range(20):
        assert _code(manager, UNKNOWN, "home/z", f"note {number}") == "saved"
    assert _code(manager, UNKNOWN, "home/z", "one more") == "rate_limit"
    freezer.tick(timedelta(hours=1, seconds=1))
    assert _code(manager, UNKNOWN, "home/z", "one more") == "saved"

    monkeypatch.setattr(manager_module, "MAX_UNVERIFIED", 21)
    assert _code(manager, UNKNOWN, "home/z", "too many") == "limit"
    monkeypatch.setattr(manager_module, "MAX_BRANCHES", len(manager.branches))
    assert _code(manager, ANNA, "home/new", "x2") == "limit"
    with pytest.raises(MemoryTreeError, match="too many branches"):
        manager.organize(ANNA, "home/new", description="d")
    memory = next(iter(manager.memories.values()))
    with pytest.raises(MemoryTreeError, match="too many branches"):
        manager.remember(ANNA, "home/new", "t", replaces=memory.id, description="d")
    with pytest.raises(MemoryTreeError, match="goes in a branch"):
        manager.remember(ANNA, "home", "t", replaces=memory.id)
    monkeypatch.setattr(manager_module, "MAX_MEMORIES", len(manager.memories))
    assert _code(manager, ANNA, "home/z", "full") == "limit"
    monkeypatch.setattr(manager_module, "MAX_SHARED_OWNERS", 2)
    with pytest.raises(MemoryTreeError, match="too many shared"):
        manager.add_shared(ANNA, "n", "d")


async def test_guards(hass: HomeAssistant, house: House, setup: Setup) -> None:
    """The manager refuses on its own what a caller should not have asked."""
    manager = await setup()
    memory = manager.memories[_remember(manager, "home/a", "x")]
    branch = manager.branches[memory.branch_id]
    home = manager.owners["home"]
    with pytest.raises(MemoryTreeError, match="cannot write"):
        manager.add_memory(UNKNOWN, home, branch, [], "y")
    with pytest.raises(MemoryTreeError, match="cannot change"):
        manager.update_memory(UNKNOWN, memory, text="y")
    with pytest.raises(MemoryTreeError, match="cannot delete"):
        manager.delete_memory(UNKNOWN, memory)
    heard = Speaker(person_id="anna", source=Source.VOICE, personal=False)
    with pytest.raises(MemoryTreeError, match="cannot write here"):
        manager.add_memory(
            heard, manager.ensure_person_owner("anna", "Anna"), None, ["a"], "y"
        )
    with pytest.raises(MemoryTreeError, match="delete a shared"):
        manager.delete_shared(UNKNOWN, home)
    manager.verify(ANNA, branch)
    changes: list[bool] = []
    remove = manager.async_add_listener(lambda: changes.append(True))
    manager.purge_expired()
    remove()
    remove()
    assert not changes


async def test_diagnostics(hass: HomeAssistant, house: House, setup: Setup) -> None:
    """Diagnostics count, and reveal neither names nor content."""
    manager = await setup()
    _remember(manager, "me/diary", "Very private")
    entry = hass.config_entries.async_entries(DOMAIN)[0]
    result = await async_get_config_entry_diagnostics(hass, entry)
    assert result["memories"] == {"account": 1}
    assert result["branches"] == 1
    text = str(result)
    for secret in ("private", "diary", "Anna", "anna"):
        assert secret not in text


async def test_replace_into_a_new_topic(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """A correction can move a memory to a topic that does not exist yet."""
    manager = await setup()
    memory_id = _remember(manager, "home/a", "Old")
    moved = manager.remember(
        ANNA, "home/b", "New", replaces=memory_id, description="Better place"
    )
    assert moved.id == memory_id
    assert manager.path(manager.branches[moved.branch_id], ANNA) == "home/b"


async def test_ids_never_collide(
    hass: HomeAssistant,
    house: House,
    setup: Setup,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A random id that is taken is drawn again."""
    manager = await setup()
    ids = iter(["owner", "branch", "aaaa", "aaaa", "cccc"])
    monkeypatch.setattr("secrets.token_hex", lambda size: next(ids))
    _remember(manager, "home/a", "one")
    second = _remember(manager, "home/a", "two")
    assert second == "cccc"


async def test_delete_detached_leaves_the_others(
    hass: HomeAssistant, house: House, setup: Setup
) -> None:
    """Deleting the tree of a removed person touches nothing else."""
    manager = await setup()
    kept = _remember(manager, "home/a", "Household")
    _remember(manager, "me/a", "Hers")
    owner = manager.person_owner("anna")
    assert owner is not None
    await remove_person(hass, "anna")
    manager.delete_detached(owner.id)
    assert list(manager.memories) == [kept]
    assert len(manager.branches) == 1
