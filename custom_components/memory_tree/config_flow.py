"""Set up and options, all from the UI."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, override

import probatio

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
    OptionsFlowWithReload,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_SHARED_DEVICES,
    CONF_SHARED_USERS,
    CONF_TRUST_VOICE,
    CONF_UNKNOWN_ACCESS,
    DOMAIN,
    UnknownAccess,
)


async def _schema(hass: HomeAssistant, current: Mapping[str, Any]) -> probatio.Schema:
    users = [
        selector.SelectOptionDict(value=user.id, label=user.name or user.id)
        for user in await hass.auth.async_get_users()
        if user.is_active and not user.system_generated
    ]
    known = {user["value"] for user in users}
    return probatio.Schema(
        {
            probatio.Required(
                CONF_UNKNOWN_ACCESS,
                default=current.get(CONF_UNKNOWN_ACCESS, UnknownAccess.CLOSED),
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=[item.value for item in UnknownAccess],
                    mode=selector.SelectSelectorMode.LIST,
                    translation_key=CONF_UNKNOWN_ACCESS,
                )
            ),
            probatio.Required(
                CONF_TRUST_VOICE, default=current.get(CONF_TRUST_VOICE, False)
            ): selector.BooleanSelector(),
            probatio.Optional(
                CONF_SHARED_USERS,
                default=[u for u in current.get(CONF_SHARED_USERS, []) if u in known],
            ): selector.SelectSelector(
                selector.SelectSelectorConfig(options=users, multiple=True)
            ),
            probatio.Optional(
                CONF_SHARED_DEVICES, default=list(current.get(CONF_SHARED_DEVICES, []))
            ): selector.DeviceSelector(selector.DeviceSelectorConfig(multiple=True)),
        }
    )


class MemoryTreeConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add the integration: one memory per Home Assistant."""

    VERSION = 1

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Ask what unidentified speakers may do before anything is stored."""
        if user_input is not None:
            return self.async_create_entry(
                title="Memory Tree", data={}, options=user_input
            )
        return self.async_show_form(
            step_id="user", data_schema=await _schema(self.hass, {})
        )

    @staticmethod
    @callback
    @override
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Return the options flow."""
        return MemoryTreeOptionsFlow()


class MemoryTreeOptionsFlow(OptionsFlowWithReload):
    """Change the choices made at setup."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Show the same choices as the setup."""
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=await _schema(self.hass, self.config_entry.options),
        )
