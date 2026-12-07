"""Base entity: two devices per entry, the voip.ms account and the OBi110."""

from __future__ import annotations

from typing import Any

from homeassistant.const import CONF_URL
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import VoiptoolingCoordinator


class VoiptoolingEntity(CoordinatorEntity[VoiptoolingCoordinator]):
    """An entity on the voip.ms account device."""

    _attr_has_entity_name = True
    _device_suffix = "account"

    def __init__(self, coordinator: VoiptoolingCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        url = entry.data[CONF_URL]
        if self._device_suffix == "obi":
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{entry.entry_id}_obi")},
                name="OBi110",
                manufacturer="Obihai",
                model="OBi110",
                configuration_url=f"{url}/device",
                via_device=(DOMAIN, f"{entry.entry_id}_account"),
            )
        else:
            self._attr_device_info = DeviceInfo(
                identifiers={(DOMAIN, f"{entry.entry_id}_account")},
                name="voip.ms account",
                manufacturer="voip.ms",
                configuration_url=url,
            )

    @property
    def summary(self) -> dict[str, Any]:
        """The latest /api/ha/summary payload."""
        return self.coordinator.data or {}

    @property
    def voipms_ok(self) -> bool:
        """voip.ms data is in the latest summary."""
        voipms = self.summary.get("voipms") or {}
        return bool(voipms.get("configured")) and not voipms.get("error")


class VoiptoolingObiEntity(VoiptoolingEntity):
    """An entity on the OBi110 device."""

    _device_suffix = "obi"
