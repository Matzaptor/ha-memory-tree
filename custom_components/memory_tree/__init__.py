"""Memory Tree: long-term memory for Assist, organised as a tree per owner."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.http import StaticPathConfig
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import Event, HomeAssistant, callback
from homeassistant.helpers import config_validation as cv, entity_registry as er
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import ConfigType
from homeassistant.loader import async_get_integration

from . import websocket_api
from .const import (
    CONF_SHARED_DEVICES,
    CONF_SHARED_USERS,
    CONF_TRUST_VOICE,
    CONF_UNKNOWN_ACCESS,
    DOMAIN,
    UnknownAccess,
)
from .identity import PERSON, async_persons
from .manager import Manager, Settings

type MemoryTreeConfigEntry = ConfigEntry[Manager]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

PANEL_PATH = "memory-tree"
_PANEL_URL = f"/{DOMAIN}_panel"
_PANEL_TITLES = {"it": "Memoria"}


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register what outlives a reload: the commands and the panel files."""
    websocket_api.async_register(hass)
    await hass.http.async_register_static_paths(
        [StaticPathConfig(_PANEL_URL, str(Path(__file__).parent / "panel"), False)]
    )
    return True


def _settings(entry: ConfigEntry) -> Settings:
    options = entry.options
    return Settings(
        unknown_access=UnknownAccess(
            options.get(CONF_UNKNOWN_ACCESS, UnknownAccess.CLOSED)
        ),
        trust_voice=options.get(CONF_TRUST_VOICE, False),
        shared_users=frozenset(options.get(CONF_SHARED_USERS, [])),
        shared_devices=frozenset(options.get(CONF_SHARED_DEVICES, [])),
    )


async def async_setup_entry(hass: HomeAssistant, entry: MemoryTreeConfigEntry) -> bool:
    """Load the memories and add the panel."""
    manager = Manager(hass, _settings(entry))
    await manager.async_load()
    entry.runtime_data = manager

    @callback
    def reconcile() -> None:
        manager.reconcile(async_persons(hass))

    @callback
    def is_removed_person(data: er.EventEntityRegistryUpdatedData) -> bool:
        return data["action"] == "remove" and data["entity_id"].startswith(f"{PERSON}.")

    @callback
    def on_removed_person(event: Event[er.EventEntityRegistryUpdatedData]) -> None:
        reconcile()

    entry.async_on_unload(
        hass.bus.async_listen(
            er.EVENT_ENTITY_REGISTRY_UPDATED,
            on_removed_person,
            event_filter=is_removed_person,
        )
    )
    reconcile()

    @callback
    def purge(now: datetime) -> None:
        manager.purge_expired()

    entry.async_on_unload(
        async_track_time_change(hass, purge, hour=3, minute=17, second=0)
    )

    version = (await async_get_integration(hass, DOMAIN)).version
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=PANEL_PATH,
        webcomponent_name="memory-tree-panel",
        module_url=f"{_PANEL_URL}/memory-tree-panel.js?v={version}",
        sidebar_title=_PANEL_TITLES.get(hass.config.language, "Memory"),
        sidebar_icon="mdi:brain",
        require_admin=False,
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: MemoryTreeConfigEntry) -> bool:
    """Save and remove the panel."""
    await entry.runtime_data.async_flush()
    frontend.async_remove_panel(hass, PANEL_PATH)
    return True


async def async_remove_entry(hass: HomeAssistant, entry: MemoryTreeConfigEntry) -> None:
    """Delete the memories together with the integration."""
    await Manager(hass, Settings()).async_remove()
