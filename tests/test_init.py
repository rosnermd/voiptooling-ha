"""Entities, availability, switches and the new-call event."""

from __future__ import annotations

from datetime import timedelta

import pytest

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import async_capture_events, async_fire_time_changed
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.voiptooling.const import DOMAIN, EVENT_CALL
from custom_components.voiptooling.todo import parse_item

from .conftest import URL


async def _setup(hass: HomeAssistant, entry) -> None:
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


async def test_entities(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.LOADED

    assert float(hass.states.get("sensor.voip_ms_account_balance").state) == 12.5
    assert hass.states.get("sensor.voip_ms_account_calls_today").state == "2"
    last = hass.states.get("sensor.voip_ms_account_last_call")
    assert last.state == "Grandma"
    assert last.attributes["direction"] == "inbound"
    assert last.attributes["allowed"] is True
    recent = hass.states.get("sensor.voip_ms_account_recent_calls")
    assert recent.state == "1"
    assert recent.attributes["calls"][0]["caller"] == "Grandma"
    allowed = hass.states.get("sensor.voip_ms_account_allowed_contacts")
    assert allowed.state == "2"
    assert allowed.attributes["contacts"][1] == {"name": "Dad", "number": "2125550187"}
    book = hass.states.get("sensor.voip_ms_account_address_book")
    assert book.state == "3"
    assert book.attributes["contacts"][0] == {
        "id": "12", "name": "Dad", "number": "2125550187", "group": "Allowed", "allowed": True, "blocked": False
    }
    assert book.attributes["contacts"][2]["note"] == "Fridays"
    assert hass.states.get("binary_sensor.voip_ms_account_low_balance").state == STATE_OFF
    assert hass.states.get("binary_sensor.phone_adapter_registered").state == STATE_ON
    assert hass.states.get("switch.phone_adapter_hide_caller_id").state == STATE_OFF
    assert hass.states.get("switch.phone_adapter_block_anonymous_calls").state == STATE_ON
    assert hass.states.get("switch.phone_adapter_do_not_disturb").state == STATE_OFF

    assert await hass.config_entries.async_unload(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.NOT_LOADED


async def test_device_only_server(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    """Without voip.ms credentials on the server, only the switches are created."""
    aioclient_mock.get(f"{URL}/api/ha/summary", json={"voipms": {"configured": False}, "settings": summary["settings"]})
    await _setup(hass, config_entry)
    assert hass.states.get("sensor.voip_ms_account_balance") is None
    assert hass.states.get("binary_sensor.phone_adapter_registered") is None
    assert hass.states.get("switch.phone_adapter_do_not_disturb").state == STATE_OFF


async def test_voipms_error_marks_sensors_unavailable(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary
) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    await _setup(hass, config_entry)
    aioclient_mock.clear_requests()
    error = {"code": "ip_not_enabled", "message": "IP not enabled"}
    failed = {"voipms": {"configured": True, "error": error}, "settings": summary["settings"]}
    aioclient_mock.get(f"{URL}/api/ha/summary", json=failed)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert hass.states.get("sensor.voip_ms_account_balance").state == STATE_UNAVAILABLE
    assert hass.states.get("switch.phone_adapter_do_not_disturb").state == STATE_OFF


async def test_unreachable_device_setting(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    summary["settings"][2] = {"name": "DoNotDisturbEnable", "reachable": False, "error": "timeout"}
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    await _setup(hass, config_entry)
    assert hass.states.get("switch.phone_adapter_do_not_disturb").state == STATE_UNAVAILABLE


async def test_switch_turn_on(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    aioclient_mock.post(
        f"{URL}/api/ha/obi/settings/DoNotDisturbEnable",
        json={"name": "DoNotDisturbEnable", "value": True, "service": "SP1", "reachable": True},
    )
    await _setup(hass, config_entry)
    await hass.services.async_call("switch", "turn_on", {"entity_id": "switch.phone_adapter_do_not_disturb"}, blocking=True)
    post = [c for c in aioclient_mock.mock_calls if c[0] == "POST"]
    assert post[0][2] == {"value": True}
    assert hass.states.get("switch.phone_adapter_do_not_disturb").state == STATE_ON


@pytest.mark.parametrize(
    ("device_model", "manufacturer", "model"),
    [("grandstream", "Grandstream", "HT802 V2"), (None, None, None)],
)
async def test_phone_adapter_device(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary, device_model, manufacturer, model
) -> None:
    """The device is called Phone adapter; its maker and model follow the server's DEVICE_MODEL."""
    if device_model:
        summary["deviceModel"] = device_model
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    await _setup(hass, config_entry)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, f"{config_entry.entry_id}_obi")})
    assert device.name == "Phone adapter"
    assert (device.manufacturer, device.model) == (manufacturer, model)
    # Unique ids are unchanged from earlier versions, so existing installs keep their entities.
    ent = er.async_get(hass).async_get("switch.phone_adapter_do_not_disturb")
    assert ent.unique_id == f"{config_entry.entry_id}_obi_DoNotDisturbEnable"


async def test_bad_token_starts_reauth(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", status=401)
    await _setup(hass, config_entry)
    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    assert any(f["context"]["source"] == "reauth" for f in hass.config_entries.flow.async_progress())


async def test_new_call_event(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    """History present at startup is not replayed; each later call fires once, oldest first."""
    events = async_capture_events(hass, EVENT_CALL)
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    await _setup(hass, config_entry)
    assert events == []

    first = summary["recentCalls"][0]
    missed = first | {"date": "2026-10-24 10:00:00", "disposition": "NO ANSWER", "seconds": 0}
    later = first | {"date": "2026-10-24 10:05:00", "callerId": "8005551234", "callerNumber": "8005551234", "contactName": None}
    summary["recentCalls"] = [later, missed, first]
    aioclient_mock.clear_requests()
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=61))
    await hass.async_block_till_done()
    assert [e.data["date"] for e in events] == ["2026-10-24 10:00:00", "2026-10-24 10:05:00"]
    assert events[0].data["disposition"] == "NO ANSWER"

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=122))
    await hass.async_block_till_done()
    assert len(events) == 2


async def test_add_contact(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    result = {
        "contact": {"id": "20", "name": "Plumber", "number": "4405550100", "note": "", "allowed": True, "blocked": False},
        "created": True,
        "deviceSync": {"state": "synced"},
    }
    aioclient_mock.post(f"{URL}/api/ha/phonebook", json=result)
    await _setup(hass, config_entry)

    response = await hass.services.async_call(
        DOMAIN,
        "add_contact",
        {"name": "Plumber", "number": "(440) 555-0100", "allowed": True},
        blocking=True,
        return_response=True,
    )
    assert response == result
    post = next(c for c in aioclient_mock.mock_calls if c[0] == "POST")
    assert post[2] == {"name": "Plumber", "number": "(440) 555-0100", "note": "", "allowed": True}


async def test_add_contact_error(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    aioclient_mock.post(
        f"{URL}/api/ha/phonebook", status=400, json={"error": {"code": "validation", "message": "number is not a phone number"}}
    )
    await _setup(hass, config_entry)
    with pytest.raises(HomeAssistantError, match="number is not a phone number"):
        await hass.services.async_call(DOMAIN, "add_contact", {"name": "X", "number": "hello"}, blocking=True)


async def test_allowed_list(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    await _setup(hass, config_entry)
    state = hass.states.get("todo.voip_ms_account_allowed_list")
    assert state.state == "2"
    items = await hass.services.async_call(
        "todo", "get_items", {"entity_id": "todo.voip_ms_account_allowed_list"}, blocking=True, return_response=True
    )
    assert [i["summary"] for i in items["todo.voip_ms_account_allowed_list"]["items"]] == [
        "Grandma (2125550142)",
        "Dad (2125550187)",
    ]


async def test_allowed_list_add_and_remove(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary
) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    added = summary["allowed"] + [{"name": "School", "number": "2165550000"}]
    aioclient_mock.post(f"{URL}/api/ha/allowed/add", json={"allowed": added, "device": {"state": "synced"}})
    aioclient_mock.post(
        f"{URL}/api/ha/allowed/remove", json={"allowed": added[1:], "device": {"state": "synced"}}
    )
    await _setup(hass, config_entry)
    entity = "todo.voip_ms_account_allowed_list"

    await hass.services.async_call("todo", "add_item", {"entity_id": entity, "item": "School 216-555-0000"}, blocking=True)
    posts = [c for c in aioclient_mock.mock_calls if c[0] == "POST"]
    assert posts[-1][2] == {"number": "216-555-0000", "name": "School"}
    assert hass.states.get(entity).state == "3"

    await hass.services.async_call("todo", "remove_item", {"entity_id": entity, "item": "2125550142"}, blocking=True)
    posts = [c for c in aioclient_mock.mock_calls if c[0] == "POST"]
    assert posts[-1][2] == {"number": "2125550142"}
    assert hass.states.get(entity).state == "2"


async def test_allowed_list_device_failure_is_reported(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary
) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    aioclient_mock.post(
        f"{URL}/api/ha/allowed/add",
        json={"allowed": summary["allowed"], "device": {"state": "failed", "message": "device timeout"}},
    )
    await _setup(hass, config_entry)
    with pytest.raises(HomeAssistantError, match="device timeout"):
        await hass.services.async_call(
            "todo", "add_item", {"entity_id": "todo.voip_ms_account_allowed_list", "item": "2125550163"}, blocking=True
        )


async def test_allowed_list_rejects_text_without_a_number(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary
) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    await _setup(hass, config_entry)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "todo", "add_item", {"entity_id": "todo.voip_ms_account_allowed_list", "item": "Grandpa"}, blocking=True
        )
    assert not [c for c in aioclient_mock.mock_calls if c[0] == "POST"]


def test_parse_item() -> None:
    assert parse_item("Dad 212-555-0163") == ("212-555-0163", "Dad")
    assert parse_item("+1 (212) 555-0163 - Dad's cell") == ("+1 (212) 555-0163", "Dad's cell")
    assert parse_item("2125550163") == ("2125550163", None)
    assert parse_item("Pizza Place (212) 555-0001") == ("(212) 555-0001", "Pizza Place")
    assert parse_item("Pizza (2125550000)") == ("2125550000", "Pizza")


BOOK = "todo.voip_ms_account_address_book"


def _calls(aioclient_mock: AiohttpClientMocker, method: str) -> list:
    return [c for c in aioclient_mock.mock_calls if c[0] == method]


async def _items(hass: HomeAssistant) -> list[dict]:
    result = await hass.services.async_call("todo", "get_items", {"entity_id": BOOK}, blocking=True, return_response=True)
    return result[BOOK]["items"]


async def test_address_book_list(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    await _setup(hass, config_entry)
    assert hass.states.get(BOOK).state == "3"
    items = await _items(hass)
    assert [(i["uid"], i["summary"]) for i in items] == [
        ("12", "Dad (2125550187)"),
        ("11", "Grandma (2125550142)"),
        ("13", "Pizza (2125550000)"),
    ]
    assert items[2]["description"] == "Fridays"


async def test_address_book_add(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    aioclient_mock.post(f"{URL}/api/ha/phonebook", json={"contact": {"id": "20"}, "created": True})
    await _setup(hass, config_entry)
    await hass.services.async_call(
        "todo", "add_item", {"entity_id": BOOK, "item": "Plumber 212-555-0100", "description": "Sinks"}, blocking=True
    )
    assert _calls(aioclient_mock, "POST")[-1][2] == {"name": "Plumber", "number": "212-555-0100", "note": "Sinks", "allowed": False}


async def test_address_book_add_existing(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    aioclient_mock.post(f"{URL}/api/ha/phonebook", json={"contact": summary["contacts"][0], "created": False})
    await _setup(hass, config_entry)
    with pytest.raises(ServiceValidationError, match="already in the address book as Dad"):
        await hass.services.async_call("todo", "add_item", {"entity_id": BOOK, "item": "Father 2125550187"}, blocking=True)


async def test_address_book_rename(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    aioclient_mock.put(f"{URL}/api/ha/phonebook/13", json={"contact": summary["contacts"][2]})
    await _setup(hass, config_entry)
    await hass.services.async_call(
        "todo",
        "update_item",
        {"entity_id": BOOK, "item": "13", "rename": "Pizza Place (212) 555-0001", "description": "Fridays"},
        blocking=True,
    )
    assert _calls(aioclient_mock, "PUT")[-1][2] == {"name": "Pizza Place", "number": "(212) 555-0001", "note": "Fridays"}


async def test_address_book_unchanged_update_is_skipped(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary
) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    await _setup(hass, config_entry)
    await hass.services.async_call("todo", "update_item", {"entity_id": BOOK, "item": "13", "description": "Fridays"}, blocking=True)
    assert not _calls(aioclient_mock, "PUT")


async def test_address_book_cannot_check_off(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    await _setup(hass, config_entry)
    with pytest.raises(ServiceValidationError, match="checked off"):
        await hass.services.async_call("todo", "update_item", {"entity_id": BOOK, "item": "13", "status": "completed"}, blocking=True)
    assert not _calls(aioclient_mock, "PUT")


async def test_address_book_delete(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    aioclient_mock.delete(f"{URL}/api/ha/phonebook/12", json={"ok": True, "deviceSync": {"state": "synced"}})
    await _setup(hass, config_entry)
    await hass.services.async_call("todo", "remove_item", {"entity_id": BOOK, "item": "Dad (2125550187)"}, blocking=True)
    assert len(_calls(aioclient_mock, "DELETE")) == 1


async def test_address_book_device_failure(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    aioclient_mock.delete(f"{URL}/api/ha/phonebook/11", json={"ok": True, "deviceSync": {"state": "failed", "message": "device timeout"}})
    await _setup(hass, config_entry)
    with pytest.raises(HomeAssistantError, match="device timeout"):
        await hass.services.async_call("todo", "remove_item", {"entity_id": BOOK, "item": "11"}, blocking=True)


async def test_address_book_needs_newer_server(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary
) -> None:
    del summary["contacts"]
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    await _setup(hass, config_entry)
    assert hass.states.get(BOOK).state == STATE_UNAVAILABLE
