"""To-do lists: the Allowed group, and the whole address book.

Allowed list: adding an item allows a number; deleting one disallows it.
Address book: adding, editing and deleting items adds, edits and deletes contacts.

Both go through the server, which changes the voip.ms Allowed group and then the phone adapter's dial plan,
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

# A phone number inside free text: optional +, an optional bracketed area code, then digits with the
# usual separators, ending in a digit. "Pizza (2125550000)" gives 2125550000; "(212) 555-0001" stays whole.
_NUMBER = re.compile(r"\+?(?:\(\d+\)[\s.-]*)?\d[\d\s().-]*\d")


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
    async_add_entities([AllowedList(coordinator), AddressBookList(coordinator)])


class AllowedList(VoiptoolingEntity, TodoListEntity):
    """Members of the Allowed group, the numbers the phone may dial."""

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
                f"voip.ms was updated, but the phone adapter's allowlist was not ({device.get('message')}). "
                "Open the Device page in voiptooling to sync it."
            )
        if device.get("state") == "skipped":
            _LOGGER.debug("Phone adapter allowlist not synced after %s %s: %s", verb, number, device.get("reason"))



def _contact_summary(contact: dict[str, Any]) -> str:
    name, number = contact.get("name") or "", contact.get("number") or ""
    return f"{name} ({number})" if name and name != number else number


def _sync_error(result: dict[str, Any]) -> str | None:
    sync = result.get("deviceSync") or {}
    if sync.get("state") == "failed":
        return (
            f"voip.ms was updated, but the phone adapter's allowlist was not ({sync.get('message')}). "
            "Open the Device page in voiptooling to sync it."
        )
    return None


class AddressBookList(VoiptoolingEntity, TodoListEntity):
    """Every phonebook contact. Add, rename or delete items to change the address book."""

    _attr_translation_key = "address_book"
    _attr_icon = "mdi:card-account-phone"
    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM
    )

    def __init__(self, coordinator: VoiptoolingCoordinator) -> None:
        super().__init__(coordinator, "address_book_list")
        self._refresh_items()

    def _contacts(self) -> list[dict[str, Any]]:
        return self.summary.get("contacts") or []

    def _refresh_items(self) -> None:
        if not self.available:
            self._attr_todo_items = None
            return
        self._attr_todo_items = [
            TodoItem(
                summary=_contact_summary(c),
                uid=c["id"],
                status=TodoItemStatus.NEEDS_ACTION,
                description=c.get("note") or None,
            )
            for c in self._contacts()
        ]

    @callback
    def _handle_coordinator_update(self) -> None:
        self._refresh_items()
        super()._handle_coordinator_update()

    @property
    def available(self) -> bool:
        # A server without /api/ha/phonebook sends no `contacts`.
        return super().available and self.voipms_ok and "contacts" in self.summary

    async def async_create_todo_item(self, item: TodoItem) -> None:
        number, name = parse_item(item.summary or "")
        result = await self._call("add", number, lambda: self.coordinator.client.add_contact(name or number, number, item.description or ""))
        if result.get("created") is False:
            existing = result.get("contact") or {}
            raise ServiceValidationError(f"{number} is already in the address book as {_contact_summary(existing)}.")

    async def async_update_todo_item(self, item: TodoItem) -> None:
        if item.status == TodoItemStatus.COMPLETED:
            await self.coordinator.async_request_refresh()
            raise ServiceValidationError("Contacts can't be checked off. Delete the item to delete the contact.")
        contact = next((c for c in self._contacts() if c.get("id") == item.uid), None)
        if contact is None:
            raise ServiceValidationError("That contact is no longer in the address book.")
        number, name = parse_item(item.summary or "")
        note = item.description or ""
        if _contact_summary(contact) == (item.summary or "").strip() and (contact.get("note") or "") == note:
            return
        await self._call(
            "update", number, lambda: self.coordinator.client.update_contact(item.uid, name or number, number, note)
        )

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        for uid in uids:
            await self._call("delete", uid, lambda uid=uid: self.coordinator.client.delete_contact(uid))

    async def _call(self, verb: str, what: str, call: Any) -> dict[str, Any]:
        try:
            result = await call()
        except VoiptoolingError as err:
            raise HomeAssistantError(f"Could not {verb} {what}: {err}") from err
        finally:
            await self.coordinator.async_request_refresh()
        if message := _sync_error(result):
            raise HomeAssistantError(message)
        return result
