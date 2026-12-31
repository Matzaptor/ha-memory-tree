"""Who is speaking.

Other integrations that recognise voices register a provider, without importing this one::

    providers = hass.data.setdefault("assist_speaker_providers", {})
    providers["my_domain"] = provider

A provider is a callback ``provider(hass, llm_context)`` returning ``None`` when it knows
nothing about the request, or a mapping with:

- ``person_id``: id of the recognised person, or None for a voice it does not know;
- ``confidence``: from 0 to 1; the provider applies its own threshold before naming anybody;
- ``isolated``: True only if the history and the system prompt of the conversation belong to
  this speaker alone. Without it, personal memories stay closed.

Providers are asked only for requests from a voice satellite, both when the prompt is built
and at every tool call.
"""

from __future__ import annotations

from collections.abc import Mapping
import logging

from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.llm import LLMContext

from .const import SPEAKER_PROVIDERS
from .manager import Settings
from .models import Source
from .permissions import UNKNOWN, Speaker

_LOGGER = logging.getLogger(__name__)

PERSON = "person"
SATELLITE = "assist_satellite"


@callback
def async_persons(hass: HomeAssistant) -> dict[str, str]:
    """Return the existing persons, id to name.

    The entity registry is loaded before any integration and keeps every person until it
    is deleted, so a person that is merely not set up yet is never taken for removed.
    """
    persons: dict[str, str] = {}
    for entry in er.async_get(hass).entities.values():
        if entry.domain != PERSON or entry.platform != PERSON:
            continue
        state = hass.states.get(entry.entity_id)
        persons[entry.unique_id] = (
            state.name if state else entry.original_name or entry.unique_id
        )
    return persons


@callback
def _person_of_user(hass: HomeAssistant, user_id: str) -> str | None:
    return next(
        (
            state.attributes.get("id")
            for state in hass.states.async_all(PERSON)
            if state.attributes.get("user_id") == user_id
        ),
        None,
    )


@callback
def async_speaker_for_user(
    hass: HomeAssistant, settings: Settings, user_id: str | None, source: Source
) -> Speaker:
    """Return who a signed-in user is."""
    if user_id is None or user_id in settings.shared_users:
        return UNKNOWN
    if (person_id := _person_of_user(hass, user_id)) is None:
        return UNKNOWN
    return Speaker(person_id=person_id, source=source, confidence=1.0, personal=True)


@callback
def async_is_satellite(hass: HomeAssistant, device_id: str | None) -> bool:
    """Whether a device is a voice satellite, shared by whoever is in the room."""
    if device_id is None:
        return False
    return any(
        entry.domain == SATELLITE
        for entry in er.async_entries_for_device(
            er.async_get(hass), device_id, include_disabled_entities=True
        )
    )


@callback
def _speaker_by_voice(
    hass: HomeAssistant, settings: Settings, llm_context: LLMContext
) -> Speaker:
    if not settings.trust_voice:
        return UNKNOWN
    for domain, provider in list(hass.data.get(SPEAKER_PROVIDERS, {}).items()):
        try:
            answer = provider(hass, llm_context)
            if answer is None:
                continue
            if not isinstance(answer, Mapping):
                raise TypeError(f"expected a mapping, got {type(answer).__name__}")
            person_id = answer.get("person_id")
            confidence = float(answer.get("confidence") or 0.0)
            isolated = answer.get("isolated") is True
        except Exception:
            # Another integration's code: whatever it does, the speaker is unknown
            _LOGGER.exception("Speaker provider %s failed", domain)
            continue
        if not isinstance(person_id, str) or person_id not in async_persons(hass):
            return UNKNOWN
        return Speaker(
            person_id=person_id,
            source=Source.VOICE,
            confidence=confidence,
            personal=isolated,
        )
    return UNKNOWN


@callback
def async_resolve_speaker(
    hass: HomeAssistant, settings: Settings, llm_context: LLMContext
) -> Speaker:
    """Return who a request of a conversation agent is for.

    A satellite is never identified by the user of its context: nobody signs in by
    talking to it.
    """
    device_id = llm_context.device_id
    if async_is_satellite(hass, device_id):
        return _speaker_by_voice(hass, settings, llm_context)
    if device_id is not None and device_id in settings.shared_devices:
        return UNKNOWN
    user_id = llm_context.context.user_id if llm_context.context else None
    return async_speaker_for_user(hass, settings, user_id, Source.ACCOUNT)
