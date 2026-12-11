"""Binary sensors: phone adapter registered with voip.ms, low balance."""

from __future__ import annotations

from homeassistant.components.binary_sensor import BinarySensorDeviceClass, BinarySensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VoiptoolingConfigEntry
from .entity import VoiptoolingDeviceEntity, VoiptoolingEntity


async def async_setup_entry(
    hass: HomeAssistant, entry: VoiptoolingConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """Both come from voip.ms, so they exist only when the server has voip.ms credentials."""
    coordinator = entry.runtime_data
    if not (coordinator.data.get("voipms") or {}).get("configured"):
        return
    # "obi_registered" is the unique id from earlier versions; kept so existing installs keep the entity.
    async_add_entities([RegisteredSensor(coordinator, "obi_registered"), LowBalanceSensor(coordinator, "low_balance")])


class RegisteredSensor(VoiptoolingDeviceEntity, BinarySensorEntity):
    """The phone adapter's sub-account is registered with voip.ms."""

    _attr_translation_key = "registered"
    _attr_device_class = BinarySensorDeviceClass.CONNECTIVITY

    @property
    def available(self) -> bool:
        return super().available and self.voipms_ok and "obiRegistration" in self.summary

    @property
    def is_on(self) -> bool | None:
        reg = self.summary.get("obiRegistration")
        return reg.get("registered") if reg else None

    @property
    def extra_state_attributes(self) -> dict[str, str] | None:
        reg = self.summary.get("obiRegistration")
        if not reg:
            return None
        return {k: reg[k] for k in ("account", "ip", "serverName", "expires") if k in reg}


class LowBalanceSensor(VoiptoolingEntity, BinarySensorEntity):
    """The balance is below the server's LOW_BALANCE_THRESHOLD."""

    _attr_translation_key = "low_balance"
    _attr_device_class = BinarySensorDeviceClass.PROBLEM

    @property
    def available(self) -> bool:
        return super().available and self.voipms_ok

    @property
    def is_on(self) -> bool | None:
        return self.summary["balance"].get("isLow")
