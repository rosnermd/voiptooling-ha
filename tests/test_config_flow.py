"""Config flow: URL + token, validated against /api/ha/summary."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.voiptooling.const import DOMAIN

from .conftest import TOKEN, URL


async def _start(hass: HomeAssistant, url: str = URL, token: str = TOKEN):
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    return await hass.config_entries.flow.async_configure(result["flow_id"], {"url": url, "token": token})


async def test_creates_entry(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, summary) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    result = await _start(hass, url=f"{URL}/")
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {"url": URL, "token": TOKEN}
    assert aioclient_mock.mock_calls[0][3]["Authorization"] == f"Bearer {TOKEN}"


async def test_bad_token(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", status=401, json={"error": {"code": "unauthorized", "message": "nope"}})
    result = await _start(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_cannot_connect(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    aioclient_mock.get(f"{URL}/api/ha/summary", exc=TimeoutError())
    result = await _start(hass)
    assert result["errors"] == {"base": "cannot_connect"}


async def test_already_configured(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    config_entry.add_to_hass(hass)
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    result = await _start(hass)
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, config_entry, summary) -> None:
    config_entry.add_to_hass(hass)
    aioclient_mock.get(f"{URL}/api/ha/summary", json=summary)
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"token": "new-token"})
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data["token"] == "new-token"
