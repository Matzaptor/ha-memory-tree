"""Diagnostics: counts only, never names or content."""

from __future__ import annotations

from collections import Counter
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from .manager import Manager


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: ConfigEntry[Manager]
) -> dict[str, Any]:
    """Return how much is stored and how the integration is set up."""
    manager = entry.runtime_data
    settings = manager.settings
    return {
        "unknown_access": settings.unknown_access,
        "trust_voice": settings.trust_voice,
        "shared_users": len(settings.shared_users),
        "shared_devices": len(settings.shared_devices),
        "owners": Counter(owner.kind for owner in manager.owners.values()),
        "detached_owners": sum(o.detached for o in manager.owners.values()),
        "branches": len(manager.branches),
        "memories": Counter(memory.source for memory in manager.memories.values()),
    }
