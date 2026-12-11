"""Actions: add a number to the voip.ms address book."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, ServiceResponse, SupportsResponse
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv

from .api import VoiptoolingError
from .const import (
    ATTR_ALLOWED,
    ATTR_CONFIG_ENTRY_ID,
    ATTR_NAME,
    ATTR_NOTE,
    ATTR_NUMBER,
    DOMAIN,
    SERVICE_ADD_CONTACT,
)
from .coordinator import VoiptoolingConfigEntry

ADD_CONTACT_SCHEMA = vol.Schema(
    {
        vol.Optional(ATTR_CONFIG_ENTRY_ID): cv.string,
        vol.Required(ATTR_NAME): vol.All(cv.string, vol.Length(min=1, max=100)),
        vol.Required(ATTR_NUMBER): vol.All(cv.string, vol.Length(min=1, max=100)),
        vol.Optional(ATTR_NOTE, default=""): vol.All(cv.string, vol.Length(max=500)),
        vol.Optional(ATTR_ALLOWED, default=False): cv.boolean,
    }
)


def _entry(hass: HomeAssistant, entry_id: str | None) -> VoiptoolingConfigEntry:
    """The entry named by config_entry_id, else the only loaded one."""
    entries = [e for e in hass.config_entries.async_entries(DOMAIN) if e.state is ConfigEntryState.LOADED]
    if entry_id:
        entries = [e for e in entries if e.entry_id == entry_id]
        if not entries:
            raise ServiceValidationError(f"No loaded voiptooling entry with id {entry_id}")
    if not entries:
        raise ServiceValidationError("voiptooling is not set up")
    if len(entries) > 1:
        raise ServiceValidationError("More than one voiptooling server is set up; pass config_entry_id")
    return entries[0]


async def _add_contact(call: ServiceCall) -> ServiceResponse:
    entry = _entry(call.hass, call.data.get(ATTR_CONFIG_ENTRY_ID))
    coordinator = entry.runtime_data
    try:
        result: dict[str, Any] = await coordinator.client.add_contact(
            call.data[ATTR_NAME], call.data[ATTR_NUMBER], call.data[ATTR_NOTE], call.data[ATTR_ALLOWED]
        )
    except VoiptoolingError as err:
        raise HomeAssistantError(f"Could not add the contact: {err}") from err
    await coordinator.async_request_refresh()
    sync = result.get("deviceSync")
    if sync and sync.get("state") == "failed":
        # The contact was saved; only the phone adapter update failed. Log it without failing the action.
        coordinator.logger.warning("Contact saved, but updating the phone adapter allowlist failed: %s", sync.get("message"))
    return result if call.return_response else None


def async_setup_services(hass: HomeAssistant) -> None:
    """Register the actions once, for every entry."""
    hass.services.async_register(
        DOMAIN, SERVICE_ADD_CONTACT, _add_contact, schema=ADD_CONTACT_SCHEMA, supports_response=SupportsResponse.OPTIONAL
    )
