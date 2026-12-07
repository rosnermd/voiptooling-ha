"""To-do list: the Allowed group. Adding an item allows a number; deleting one disallows it.

Both go through the server, which changes the voip.ms Allowed group and then the OBi DigitMap,
exactly like Allow / Disallow in the web UI.
"""

from __future__ import annotations

import logging
import re
from typing import Any

from homeassistant.components.todo import TodoItem, TodoItemStatus, TodoListEntity, TodoListEntityFeature
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .api import VoiptoolingError
from .coordinator import VoiptoolingConfigEntry, VoiptoolingCoordinator
from .entity import VoiptoolingEntity

_LOGGER = logging.getLogger(__name__)

# A phone number inside free text: optional +, then digits with the usual separators, ending in a digit.
_NUMBER = re.compile(r"\+?\d[\d\s().-]*\d")


def parse_item(text: str) -> tuple[str, str | None]:
    """Split "Dad 212-555-0163" into (number, name). The longest digit run is the number; the rest is the name."""
    matches = list(_NUMBER.finditer(text))
    if not matches:
        raise ServiceValidationError(f'No phone number in "{text}". Enter a number, optionally with a name: "Dad 212-555-0163"')
    best = max(matches, key=lambda m: len(re.sub(r"\D", "", m.group())))
    name = (text[: best.start()] + " " + text[best.end() :]).strip(" \t-:,()")
    return best.group().strip(), " ".join(name.split()) or None


def _item(contact: dict[str, Any]) -> TodoItem:
    name, number = contact.get("name") or "", contact.get("number") or ""
    summary = f"{name} ({number})" if name and name != number else number
    return TodoItem(summary=summary, uid=number, status=TodoItemStatus.NEEDS_ACTION)


async def async_setup_entry(
    hass: HomeAssistant, entry: VoiptoolingConfigEntry, async_add_entities: AddConfigEntryEntitiesCallback
) -> None:
    """The list exists only when the server has voip.ms credentials."""
    coordinator = entry.runtime_data
    if not (coordinator.data.get("voipms") or {}).get("configured"):
        return
    async_add_entities([AllowedList(coordinator)])


class AllowedList(VoiptoolingEntity, TodoListEntity):
    """Members of the Allowed group, the numbers the OBi may dial."""

    _attr_translation_key = "allowed_list"
    _attr_icon = "mdi:account-check"
    _attr_supported_features = TodoListEntityFeature.CREATE_TODO_ITEM | TodoListEntityFeature.DELETE_TODO_ITEM

    def __init__(self, coordinator: VoiptoolingCoordinator) -> None:
        super().__init__(coordinator, "allowed_list")
        self._refresh_items()

    def _refresh_items(self) -> None:
        self._attr_todo_items = [_item(c) for c in self.summary.get("allowed") or []] if self.voipms_ok else None

    @callback
    def _handle_coordinator_update(self) -> None:
        self._refresh_items()
        super()._handle_coordinator_update()

    @property
    def available(self) -> bool:
        return super().available and self.voipms_ok

    async def async_create_todo_item(self, item: TodoItem) -> None:
        number, name = parse_item(item.summary or "")
        await self._apply("allow", lambda: self.coordinator.client.allow(number, name), number)

    async def async_update_todo_item(self, item: TodoItem) -> None:
        raise ServiceValidationError("Allowed contacts can't be edited here. Delete the item and add it again, or rename it in the web UI.")

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        for uid in uids:
            await self._apply("disallow", lambda uid=uid: self.coordinator.client.disallow(uid), uid)

    async def _apply(self, verb: str, call: Any, number: str) -> None:
        try:
            result = await call()
        except VoiptoolingError as err:
            raise HomeAssistantError(f"Could not {verb} {number}: {err}") from err
        # Show the new list right away instead of waiting for the next poll.
        self.coordinator.async_set_updated_data(dict(self.coordinator.data) | {"allowed": result.get("allowed") or []})
        device = result.get("device") or {}
        if device.get("state") == "failed":
            raise HomeAssistantError(
                f"voip.ms was updated, but the OBi allowlist was not ({device.get('message')}). "
                "Open the Device page in voiptooling to sync it."
            )
        if device.get("state") == "skipped":
            _LOGGER.debug("OBi allowlist not synced after %s %s: %s", verb, number, device.get("reason"))
