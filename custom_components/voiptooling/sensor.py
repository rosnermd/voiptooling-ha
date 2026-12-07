"""Sensors: balance, spending, last call, recent calls, the Allowed list and the address book."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .coordinator import VoiptoolingConfigEntry, VoiptoolingCoordinator
from .entity import VoiptoolingEntity

# Fields of a CallRecord kept in the recent-calls attribute (rate/total/description are dropped to keep it small).
CALL_FIELDS = (
    "date",
    "direction",
    "contactName",
    "callerId",
    "callerNumber",
    "destination",
    "disposition",
    "duration",
    "seconds",
    "allowed",
    "blocked",
)


def _caller(call: dict[str, Any]) -> str:
    """Who the call was with: contact name, else the caller ID / destination as shown by voip.ms."""
    if call.get("contactName"):
        return call["contactName"]
    if call.get("direction") == "outbound":
        return call.get("destination", "")
    return call.get("callerId", "")


# Fields of a Contact kept in the address-book attribute, renamed to HA style; empty values are dropped.
CONTACT_FIELDS = {
    "id": "id",
    "name": "name",
    "number": "number",
    "groupName": "group",
    "note": "note",
    "speedDial": "speed_dial",
    "allowed": "allowed",
    "blocked": "blocked",
}


def _contact(c: dict[str, Any]) -> dict[str, Any]:
    return {out: c[k] for k, out in CONTACT_FIELDS.items() if c.get(k) not in (None, "")}


def _brief(call: dict[str, Any]) -> dict[str, Any]:
    return {k: call[k] for k in CALL_FIELDS if k in call} | {"caller": _caller(call)}


def _last_call(s: dict[str, Any]) -> dict[str, Any] | None:
    calls = s.get("recentCalls") or []
    return calls[0] if calls else None


@dataclass(frozen=True, kw_only=True)
class VoiptoolingSensorDescription(SensorEntityDescription):
    """A sensor computed from the summary."""

    value_fn: Callable[[dict[str, Any]], Any]
    attrs_fn: Callable[[dict[str, Any]], dict[str, Any] | None] = lambda s: None


SENSORS: tuple[VoiptoolingSensorDescription, ...] = (
    VoiptoolingSensorDescription(
        key="balance",
        translation_key="balance",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        value_fn=lambda s: s["balance"]["balance"],
        attrs_fn=lambda s: {"low_balance_threshold": s["balance"].get("lowBalanceThreshold")},
    ),
    VoiptoolingSensorDescription(
        key="spent_today",
        translation_key="spent_today",
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        value_fn=lambda s: s["balance"].get("spentToday"),
    ),
    VoiptoolingSensorDescription(
        key="calls_today",
        translation_key="calls_today",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda s: s["balance"].get("callsToday"),
    ),
    VoiptoolingSensorDescription(
        key="last_call",
        translation_key="last_call",
        value_fn=lambda s: _caller(c) if (c := _last_call(s)) else None,
        attrs_fn=lambda s: _brief(c) if (c := _last_call(s)) else None,
    ),
    VoiptoolingSensorDescription(
        key="recent_calls",
        translation_key="recent_calls",
        value_fn=lambda s: len(s.get("recentCalls") or []),
        attrs_fn=lambda s: {"calls": [_brief(c) for c in s.get("recentCalls") or []]},
    ),
    VoiptoolingSensorDescription(
        key="allowed_contacts",
        translation_key="allowed_contacts",
        value_fn=lambda s: len(s.get("allowed") or []),
        attrs_fn=lambda s: {"contacts": s.get("allowed") or []},
    ),
    VoiptoolingSensorDescription(
        key="address_book",
        translation_key="address_book",
        value_fn=lambda s: len(s.get("contacts") or []),
        attrs_fn=lambda s: {"contacts": [_contact(c) for c in s.get("contacts") or []]},
    ),
)

# Sensors whose `contacts` attribute can be large (HA's recorder skips attributes over 16 KB anyway).
UNRECORDED = {"address_book"}


async def async_setup_entry(
    hass: HomeAssistant, entry: VoiptoolingConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """voip.ms sensors exist only when the server has voip.ms credentials."""
    coordinator = entry.runtime_data
    if not (coordinator.data.get("voipms") or {}).get("configured"):
        return
    async_add_entities(
        (VoiptoolingUnrecordedSensor if d.key in UNRECORDED else VoiptoolingSensor)(coordinator, d) for d in SENSORS
    )


class VoiptoolingSensor(VoiptoolingEntity, SensorEntity):
    """A voip.ms account sensor."""

    entity_description: VoiptoolingSensorDescription

    def __init__(self, coordinator: VoiptoolingCoordinator, description: VoiptoolingSensorDescription) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        if description.device_class == SensorDeviceClass.MONETARY:
            # voip.ms bills in the account's currency; HA's configured currency is the best guess.
            self._attr_native_unit_of_measurement = coordinator.hass.config.currency

    @property
    def available(self) -> bool:
        return super().available and self.voipms_ok

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.summary)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        return self.entity_description.attrs_fn(self.summary)


class VoiptoolingUnrecordedSensor(VoiptoolingSensor):
    """A sensor whose `contacts` list stays out of the history database."""

    _unrecorded_attributes = frozenset({"contacts"})
