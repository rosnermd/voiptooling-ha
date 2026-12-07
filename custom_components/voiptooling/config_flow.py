"""Config flow: the voiptooling server URL and its HA_API_TOKEN."""

from __future__ import annotations

import logging
from collections.abc import Mapping
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_URL
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType

from .api import VoiptoolingAuthError, VoiptoolingClient, VoiptoolingConnectionError, VoiptoolingError
from .const import CONF_TOKEN, DOMAIN

_LOGGER = logging.getLogger(__name__)

TOKEN_SELECTOR = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_URL): TextSelector(TextSelectorConfig(type=TextSelectorType.URL)),
        vol.Required(CONF_TOKEN): TOKEN_SELECTOR,
    }
)


class VoiptoolingConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for voiptooling."""

    VERSION = 1

    async def _validate(self, url: str, token: str) -> str | None:
        """Return an error key, or None when the server accepts the token."""
        client = VoiptoolingClient(async_get_clientsession(self.hass), url, token)
        try:
            await client.get_summary()
        except VoiptoolingAuthError:
            return "invalid_auth"
        except VoiptoolingConnectionError:
            return "cannot_connect"
        except VoiptoolingError:
            _LOGGER.exception("Unexpected response from voiptooling")
            return "unknown"
        return None

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the server URL and token."""
        errors: dict[str, str] = {}
        if user_input is not None:
            url = user_input[CONF_URL].strip().rstrip("/")
            await self.async_set_unique_id(url.lower())
            self._abort_if_unique_id_configured()
            if (error := await self._validate(url, user_input[CONF_TOKEN])) is None:
                return self.async_create_entry(title=url, data={CONF_URL: url, CONF_TOKEN: user_input[CONF_TOKEN]})
            errors["base"] = error
        return self.async_show_form(
            step_id="user", data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input), errors=errors
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """The token stopped working (rotated HA_API_TOKEN)."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for a new token."""
        entry = self._get_reauth_entry()
        errors: dict[str, str] = {}
        if user_input is not None:
            if (error := await self._validate(entry.data[CONF_URL], user_input[CONF_TOKEN])) is None:
                return self.async_update_reload_and_abort(entry, data_updates={CONF_TOKEN: user_input[CONF_TOKEN]})
            errors["base"] = error
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=vol.Schema({vol.Required(CONF_TOKEN): TOKEN_SELECTOR}), errors=errors
        )
