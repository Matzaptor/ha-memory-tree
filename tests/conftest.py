"""A small household: an administrator, two other accounts and a satellite."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any

import pytest

from custom_components.memory_tree.const import DOMAIN
from custom_components.memory_tree.manager import Manager
from homeassistant.auth.const import GROUP_ID_ADMIN, GROUP_ID_USER
from homeassistant.auth.models import User
from homeassistant.core import Context, HomeAssistant
from homeassistant.helpers import device_registry as dr, entity_registry as er, llm
from homeassistant.setup import async_setup_component
from pytest_homeassistant.common import MockConfigEntry


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Load the integration from custom_components."""


@dataclass
class House:
    """The accounts and devices of the tests. Anna is the administrator."""

    anna: User
    ben: User
    # An account without a person, such as the one of a wall tablet
    tablet: User
    satellite: str
    phone: str


@pytest.fixture
async def house(hass: HomeAssistant) -> House:
    """Create the accounts, the persons and two devices."""
    await hass.auth.async_create_user("Owner", group_ids=[GROUP_ID_ADMIN])
    anna = await hass.auth.async_create_user("Anna", group_ids=[GROUP_ID_ADMIN])
    ben = await hass.auth.async_create_user("Ben", group_ids=[GROUP_ID_USER])
    tablet = await hass.auth.async_create_user("Tablet", group_ids=[GROUP_ID_USER])
    assert await async_setup_component(hass, "homeassistant", {})
    assert await async_setup_component(hass, "person", {})
    for name, user in (("Anna", anna), ("Ben", ben)):
        await add_person(hass, name, user.id)

    source = MockConfigEntry(domain="test")
    source.add_to_hass(hass)
    devices = dr.async_get(hass)
    satellite = devices.async_get_or_create(
        config_entry_id=source.entry_id, identifiers={("test", "satellite")}
    )
    er.async_get(hass).async_get_or_create(
        "assist_satellite", "test", "kitchen", device_id=satellite.id
    )
    phone = devices.async_get_or_create(
        config_entry_id=source.entry_id, identifiers={("test", "phone")}
    )
    return House(anna, ben, tablet, satellite.id, phone.id)


async def add_person(hass: HomeAssistant, name: str, user_id: str | None = None) -> str:
    """Create a person as the UI does and return its id."""
    collection = hass.data["person"].storage_collection
    item = await collection.async_create_item(
        {"name": name, "user_id": user_id, "device_trackers": []}
    )
    await hass.async_block_till_done()
    return str(item["id"])


async def remove_person(hass: HomeAssistant, person_id: str) -> None:
    """Delete a person as the UI does."""
    await hass.data["person"].storage_collection.async_delete_item(person_id)
    await hass.async_block_till_done()


type Setup = Callable[..., Awaitable[Manager]]


@pytest.fixture
def setup(hass: HomeAssistant, house: House) -> Setup:
    """Set up the integration with the given options."""

    async def _setup(**options: Any) -> Manager:
        entry = MockConfigEntry(domain=DOMAIN, options=options, title="Memory Tree")
        entry.add_to_hass(hass)
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
        manager: Manager = entry.runtime_data
        return manager

    return _setup


def context(
    user: User | None = None,
    device_id: str | None = None,
    *,
    assistant: str = "conversation",
    agent_id: str | None = "conversation.test",
) -> llm.LLMContext:
    """Return the context of a sentence said to a conversation agent."""
    return llm.LLMContext(
        platform="test",
        context=Context(user_id=user.id if user else None),
        language="en",
        assistant=assistant,
        device_id=device_id,
        agent_id=agent_id,
    )


async def assist(hass: HomeAssistant, llm_context: llm.LLMContext) -> llm.APIInstance:
    """Return the Assist API as the agent gets it."""
    return await llm.async_get_api(hass, llm.LLM_API_ASSIST, llm_context)


async def call(api: llm.APIInstance, tool: str, /, **args: Any) -> dict[str, Any]:
    """Call a memory tool through Home Assistant and return what the model reads."""
    result = await api.async_call_tool(
        llm.ToolInput(tool_name=f"memory_tree__{tool}", tool_args=args)
    )
    assert result.error == ("error" in result.data)
    return dict(result.data)


def tool_names(api: llm.APIInstance) -> set[str]:
    """Return the memory tools offered to the model."""
    return {
        t.name.removeprefix("memory_tree__")
        for t in api.tools
        if t.name.startswith("memory_tree__")
    }
