"""Polls /api/ha/summary and fires an event for each new call record."""

from __future__ import annotations

import logging
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import VoiptoolingAuthError, VoiptoolingClient, VoiptoolingError
from .const import DOMAIN, EVENT_CALL, SCAN_INTERVAL

_LOGGER = logging.getLogger(__name__)

type VoiptoolingConfigEntry = ConfigEntry[VoiptoolingCoordinator]


def call_key(call: dict[str, Any]) -> tuple[str, str, str]:
    """CDR rows carry no id here, so a call is identified by when, who and where."""
    return (call.get("date", ""), call.get("callerId", ""), call.get("destination", ""))


class VoiptoolingCoordinator(DataUpdateCoordinator[dict[str, Any]]):
    """One summary request per interval feeds every entity."""

    config_entry: VoiptoolingConfigEntry

    def __init__(self, hass: HomeAssistant, entry: VoiptoolingConfigEntry, client: VoiptoolingClient) -> None:
        super().__init__(hass, _LOGGER, config_entry=entry, name=DOMAIN, update_interval=SCAN_INTERVAL)
        self.client = client
        self._seen_calls: set[tuple[str, str, str]] | None = None
        self._last_voipms_error: str | None = None

    async def _async_update_data(self) -> dict[str, Any]:
        try:
            data = await self.client.get_summary()
        except VoiptoolingAuthError as err:
            raise ConfigEntryAuthFailed(str(err)) from err
        except VoiptoolingError as err:
            raise UpdateFailed(str(err)) from err

        # A voip.ms failure (e.g. ip_not_enabled) still returns the device settings, so it is logged, not raised.
        error = (data.get("voipms") or {}).get("error")
        message = f"{error.get('code')}: {error.get('message')}" if error else None
        if message and message != self._last_voipms_error:
            _LOGGER.warning("voiptooling could not read voip.ms: %s", message)
        self._last_voipms_error = message

        self._fire_new_calls(data.get("recentCalls"))
        return data

    def _fire_new_calls(self, calls: list[dict[str, Any]] | None) -> None:
        if calls is None:
            return
        keys = [call_key(c) for c in calls]
        if self._seen_calls is None:
            # First successful read: remember what's there without replaying history.
            self._seen_calls = set(keys)
            return
        # Oldest first, so automations see calls in the order they happened.
        for call, key in reversed(list(zip(calls, keys, strict=True))):
            if key not in self._seen_calls:
                self.hass.bus.async_fire(EVENT_CALL, call)
        self._seen_calls = set(keys)
