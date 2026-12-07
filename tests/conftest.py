"""Fixtures: a fake /api/ha summary and a config entry."""

from __future__ import annotations

import copy
from typing import Any

import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.voiptooling.const import CONF_TOKEN, DOMAIN

URL = "http://voiptooling.local:8080"
TOKEN = "ha-token-0123456789abcdef"

SUMMARY: dict[str, Any] = {
    "voipms": {"configured": True},
    "balance": {"balance": 12.5, "spentToday": 0.1, "callsToday": 2, "lowBalanceThreshold": 5, "isLow": False},
    "obiRegistration": {"account": "100000_home", "registered": True, "ip": "203.0.113.7", "serverName": "chicago"},
    "recentCalls": [
        {
            "date": "2026-10-24 09:15:00",
            "callerId": '"Grandma" <2125550142>',
            "callerNumber": "2125550142",
            "destination": "5550001111",
            "description": "Inbound",
            "account": "100000_home",
            "disposition": "ANSWERED",
            "duration": "00:00:42",
            "seconds": 42,
            "total": 0.01,
            "direction": "inbound",
            "contactName": "Grandma",
            "blocked": False,
            "allowed": True,
        }
    ],
    "allowed": [{"name": "Grandma", "number": "2125550142"}, {"name": "Dad", "number": "2125550187"}],
    "contacts": [
        {"id": "12", "name": "Dad", "number": "2125550187", "callerId": "", "speedDial": "", "note": "",
         "groupId": "5", "groupName": "Allowed", "blocked": False, "allowed": True},
        {"id": "11", "name": "Grandma", "number": "2125550142", "callerId": "", "speedDial": "", "note": "",
         "groupId": "5", "groupName": "Allowed", "blocked": False, "allowed": True},
        {"id": "13", "name": "Pizza", "number": "2125550000", "callerId": "", "speedDial": "", "note": "Fridays",
         "blocked": False, "allowed": False},
    ],
    "settings": [
        {"name": "AnonymousCallEnable", "value": False, "service": "SP1", "reachable": True},
        {"name": "AnonymousCallBlockEnable", "value": True, "service": "SP1", "reachable": True},
        {"name": "DoNotDisturbEnable", "value": False, "service": "SP1", "reachable": True},
    ],
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations):
    """Load custom_components/ in every test."""
    return


@pytest.fixture
def summary() -> dict[str, Any]:
    return copy.deepcopy(SUMMARY)


@pytest.fixture
def config_entry() -> MockConfigEntry:
    return MockConfigEntry(domain=DOMAIN, title=URL, unique_id=URL, data={"url": URL, CONF_TOKEN: TOKEN})
