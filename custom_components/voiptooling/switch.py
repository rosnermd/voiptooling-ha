"""Switches: the phone adapter's calling-feature toggles. Changing one reboots the adapter."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import VoiptoolingError
from .const import SETTING_ANONYMOUS_CALL, SETTING_ANONYMOUS_CALL_BLOCK, SETTING_DO_NOT_DISTURB
from .coordinator import VoiptoolingConfigEntry, VoiptoolingCoordinator
from .entity import VoiptoolingDeviceEntity

SWITCHES: dict[str, tuple[str, str]] = {
    # server setting name: (translation key, icon)
    SETTING_ANONYMOUS_CALL: ("hide_caller_id", "mdi:incognito"),
    SETTING_ANONYMOUS_CALL_BLOCK: ("block_anonymous", "mdi:phone-cancel"),
    SETTING_DO_NOT_DISTURB: ("do_not_disturb", "mdi:bell-off"),
}


async def async_setup_entry(
    hass: HomeAssistant, entry: VoiptoolingConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """One switch per device setting the server reports."""
    coordinator = entry.runtime_data
    names = [s["name"] for s in coordinator.data.get("settings") or [] if s["name"] in SWITCHES]
    async_add_entities(DeviceSettingSwitch(coordinator, name) for name in names)


class DeviceSettingSwitch(VoiptoolingDeviceEntity, SwitchEntity):
    """A phone adapter calling-feature toggle."""

    def __init__(self, coordinator: VoiptoolingCoordinator, setting: str) -> None:
        # The "obi_" prefix is from earlier versions; kept so existing installs keep the entity.
        super().__init__(coordinator, f"obi_{setting}")
        self._setting = setting
        self._attr_translation_key, self._attr_icon = SWITCHES[setting]

    def _current(self) -> dict[str, Any] | None:
        return next((s for s in self.summary.get("settings") or [] if s["name"] == self._setting), None)

    @property
    def available(self) -> bool:
        s = self._current()
        return super().available and s is not None and s.get("reachable") is True and "value" in s

    @property
    def is_on(self) -> bool | None:
        s = self._current()
        return s.get("value") if s else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self._set(True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self._set(False)

    async def _set(self, value: bool) -> None:
        try:
            result = await self.coordinator.client.set_setting(self._setting, value)
        except VoiptoolingError as err:
            raise HomeAssistantError(f"Could not change {self._setting}: {err}") from err
        # Show the device's answer right away instead of waiting for the next poll.
        data = dict(self.coordinator.data)
        data["settings"] = [result if s["name"] == self._setting else s for s in data.get("settings") or []]
        self.coordinator.async_set_updated_data(data)
