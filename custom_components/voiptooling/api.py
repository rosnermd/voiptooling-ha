"""HTTP client for the voiptooling server's Home Assistant API."""

from __future__ import annotations

from typing import Any

import aiohttp

# Changing a device setting reboots the phone adapter, which takes about a minute.
SUMMARY_TIMEOUT = aiohttp.ClientTimeout(total=45)
SETTING_TIMEOUT = aiohttp.ClientTimeout(total=120)


class VoiptoolingError(Exception):
    """The server returned an error."""


class VoiptoolingAuthError(VoiptoolingError):
    """The bearer token was rejected (401) or the HA API is disabled (404)."""


class VoiptoolingConnectionError(VoiptoolingError):
    """The server could not be reached."""


class VoiptoolingClient:
    """Talks to /api/ha/* with Authorization: Bearer <HA_API_TOKEN>."""

    def __init__(self, session: aiohttp.ClientSession, url: str, token: str) -> None:
        self._session = session
        self._url = url.rstrip("/")
        self._headers = {"Authorization": f"Bearer {token}"}

    async def get_summary(self) -> dict[str, Any]:
        """GET /api/ha/summary."""
        return await self._request("GET", "/api/ha/summary", timeout=SUMMARY_TIMEOUT)

    async def set_setting(self, name: str, value: bool) -> dict[str, Any]:
        """POST /api/ha/obi/settings/<name>. Reboots the phone adapter when the value changes."""
        return await self._request(
            "POST", f"/api/ha/obi/settings/{name}", json={"value": value}, timeout=SETTING_TIMEOUT
        )

    async def add_contact(self, name: str, number: str, note: str = "", allowed: bool = False) -> dict[str, Any]:
        """POST /api/ha/phonebook. With allowed=True the phone adapter's dial plan is updated, which reboots it."""
        body = {"name": name, "number": number, "note": note, "allowed": allowed}
        return await self._request("POST", "/api/ha/phonebook", json=body, timeout=SETTING_TIMEOUT)

    async def update_contact(self, contact_id: str, name: str, number: str, note: str) -> dict[str, Any]:
        """PUT /api/ha/phonebook/<id>. Caller ID override, speed dial and group are kept."""
        body = {"name": name, "number": number, "note": note}
        return await self._request("PUT", f"/api/ha/phonebook/{contact_id}", json=body, timeout=SETTING_TIMEOUT)

    async def delete_contact(self, contact_id: str) -> dict[str, Any]:
        """DELETE /api/ha/phonebook/<id>. Permanent."""
        return await self._request("DELETE", f"/api/ha/phonebook/{contact_id}", timeout=SETTING_TIMEOUT)

    async def allow(self, number: str, name: str | None = None) -> dict[str, Any]:
        """POST /api/ha/allowed/add. Adds to the voip.ms Allowed group, then the phone adapter's dial plan."""
        body: dict[str, Any] = {"number": number}
        if name:
            body["name"] = name
        return await self._request("POST", "/api/ha/allowed/add", json=body, timeout=SETTING_TIMEOUT)

    async def disallow(self, number: str) -> dict[str, Any]:
        """POST /api/ha/allowed/remove. Removes from the voip.ms Allowed group, then the phone adapter's dial plan."""
        return await self._request("POST", "/api/ha/allowed/remove", json={"number": number}, timeout=SETTING_TIMEOUT)

    async def _request(self, method: str, path: str, *, timeout: aiohttp.ClientTimeout, json: Any = None) -> dict[str, Any]:
        try:
            async with self._session.request(
                method, f"{self._url}{path}", headers=self._headers, json=json, timeout=timeout
            ) as resp:
                if resp.status in (401, 404):
                    raise VoiptoolingAuthError(await _error_message(resp))
                if resp.status >= 400:
                    raise VoiptoolingError(await _error_message(resp))
                return await resp.json()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise VoiptoolingConnectionError(str(err) or type(err).__name__) from err


async def _error_message(resp: aiohttp.ClientResponse) -> str:
    try:
        body = await resp.json(content_type=None)
        return f"{resp.status} {body['error']['code']}: {body['error']['message']}"
    except (ValueError, KeyError, TypeError, aiohttp.ClientError):
        return f"HTTP {resp.status}"
