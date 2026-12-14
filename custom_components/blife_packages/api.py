"""Client for the BLife (Spike platform) API.

Auth:     POST {AUTH_BASE_URL}/api/login-user  {"email", "password"}
          -> {"value": {"token": <JWT>, "type": "Bearer", "expiresOn": ...}}
Clients:  GET  {AUTH_BASE_URL}/api/user-access -> which client API host the account uses
Packages: POST https://api-{host}/query  (GraphQL `packages` query)
Detail:   GET  https://api-{host}/mobile/v1/delivery/{id}

There is no refresh token: the JWT lasts weeks and the app signs in again when it
expires, so this client logs in again on any 401.
"""

from __future__ import annotations

import base64
import json
import logging
import re
from typing import Any

import aiohttp

from .const import (
    AUTH_BASE_URL,
    DEFAULT_API_HOST,
    PACKAGES_PAGE_SIZE,
    SPIKE_METADATA,
    SPIKE_ORIGIN,
)

_LOGGER = logging.getLogger(__name__)

_UUID_RE = re.compile(r"^[0-9a-fA-F-]{36}$")
_TIMEOUT = aiohttp.ClientTimeout(total=30)

PACKAGES_QUERY = (
    "query {packages(where: {recipient: {userId: {eq: \"%s\"}}}, "
    "order: {createdDate: DESC}, first: %d)"
    "{nodes {id, reference, status, createdDate, collectedDate}, "
    "pageInfo {endCursor, hasNextPage}, totalCount}}"
)


class BLifeError(Exception):
    """Base error for the BLife API."""


class BLifeAuthError(BLifeError):
    """Credentials were rejected."""


class BLifeConnectionError(BLifeError):
    """The API could not be reached or answered with a server error."""


def decode_jwt_claims(token: str) -> dict[str, Any]:
    """Return the (unverified) claims of a JWT; only used to read the user ID."""
    try:
        payload = token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        return json.loads(base64.urlsafe_b64decode(payload))
    except (IndexError, ValueError) as err:
        raise BLifeError("Login returned an unreadable token") from err


class BLifeApiClient:
    """Talks to the BLife / Spike API for one account."""

    def __init__(self, session: aiohttp.ClientSession, email: str, password: str) -> None:
        """Initialize the client."""
        self._session = session
        self._email = email
        self._password = password
        self._token: str | None = None
        self.user_id: str | None = None
        self.api_base: str = f"https://api-{DEFAULT_API_HOST}"

    @staticmethod
    def _headers(token: str | None = None) -> dict[str, str]:
        headers = {
            "Accept": "application/json, text/plain, */*",
            "Content-Type": "application/json",
            "x-spike-origin": SPIKE_ORIGIN,
            "x-spike-metadata": SPIKE_METADATA,
        }
        if token:
            headers["Authorization"] = f"Bearer {token}"
        return headers

    async def async_login(self) -> None:
        """Sign in and discover the account's API host."""
        try:
            async with self._session.post(
                f"{AUTH_BASE_URL}/api/login-user",
                headers=self._headers(),
                json={"email": self._email, "password": self._password},
                timeout=_TIMEOUT,
            ) as resp:
                if resp.status in (400, 401, 403):
                    raise BLifeAuthError(await _error_code(resp))
                if resp.status != 200:
                    raise BLifeConnectionError(f"Login returned HTTP {resp.status}")
                body = await resp.json(content_type=None)
        except aiohttp.ClientError as err:
            raise BLifeConnectionError(f"Login failed: {err}") from err

        value = (body or {}).get("value")
        # The live API wraps the JWT: {"value": {"token", "type", "expiresOn"}}.
        token = value.get("token") if isinstance(value, dict) else value
        if not isinstance(token, str) or not token:
            raise BLifeError("Login response did not contain a token")

        claims = decode_jwt_claims(token)
        user_id = claims.get("userId")
        if not isinstance(user_id, str) or not _UUID_RE.match(user_id):
            raise BLifeError("Login token has no valid user ID")

        self._token = token
        self.user_id = user_id
        self.api_base = await self._async_discover_api_base(claims.get("x-spike-client-id"))

    async def _async_discover_api_base(self, client_id: str | None) -> str:
        """Pick the API host for this account (falls back to BLife's host)."""
        try:
            async with self._session.get(
                f"{AUTH_BASE_URL}/api/user-access",
                headers=self._headers(self._token),
                timeout=_TIMEOUT,
            ) as resp:
                if resp.status != 200:
                    return self.api_base
                body = await resp.json(content_type=None)
        except (aiohttp.ClientError, ValueError):
            return self.api_base

        clients = ((body or {}).get("value") or {}).get("clients") or []
        chosen = next((c for c in clients if c.get("clientId") == client_id), None)
        if chosen is None and clients:
            chosen = clients[0]
        api_url = (chosen or {}).get("apiUrl")
        if not api_url:
            return self.api_base
        if api_url.startswith("http"):
            return api_url.rstrip("/")
        return f"https://api-{api_url}"

    async def _async_request(
        self, method: str, path: str, json_body: Any = None, _retry: bool = True
    ) -> Any:
        """Make an authenticated request, signing in again once on 401."""
        if self._token is None:
            await self.async_login()
        try:
            async with self._session.request(
                method,
                f"{self.api_base}{path}",
                headers=self._headers(self._token),
                json=json_body,
                timeout=_TIMEOUT,
            ) as resp:
                if resp.status == 401:
                    if not _retry:
                        raise BLifeAuthError("Token rejected after signing in again")
                    _LOGGER.debug("BLife token expired, signing in again")
                    self._token = None
                    return await self._async_request(method, path, json_body, _retry=False)
                if resp.status != 200:
                    raise BLifeConnectionError(f"{path} returned HTTP {resp.status}")
                return await resp.json(content_type=None)
        except aiohttp.ClientError as err:
            raise BLifeConnectionError(f"{path} failed: {err}") from err
        except ValueError as err:
            raise BLifeConnectionError(f"{path} returned invalid JSON") from err

    async def async_get_account_info(self) -> dict[str, Any]:
        """Return the account profile (firstName, surname, unitName...)."""
        body = await self._async_request("GET", "/v1/account/info")
        return (body or {}).get("value") or {}

    async def async_get_packages(self, limit: int = PACKAGES_PAGE_SIZE) -> list[dict[str, Any]]:
        """Return the newest packages addressed to this account."""
        if self._token is None:
            await self.async_login()
        query = PACKAGES_QUERY % (self.user_id, int(limit))
        body = await self._async_request("POST", "/query", {"query": query})
        if body and body.get("errors"):
            messages = "; ".join(str(e.get("message")) for e in body["errors"])
            raise BLifeError(f"Packages query failed: {messages}")
        return (((body or {}).get("data") or {}).get("packages") or {}).get("nodes") or []

    async def async_get_package_detail(self, package_id: str) -> dict[str, Any]:
        """Return one package with its access code, unit and custom fields."""
        if not _UUID_RE.match(package_id):
            raise BLifeError("Invalid package ID")
        body = await self._async_request("GET", f"/mobile/v1/delivery/{package_id}")
        return (body or {}).get("value") or {}

    async def async_get_delivery_fields(self) -> dict[str, str]:
        """Map custom field IDs to field names (courierName, trackingNo...)."""
        body = await self._async_request("GET", "/v1/data-management/custom-fields/delivery")
        return {
            f["id"]: f.get("fieldName") or f.get("name") or ""
            for f in (body or {}).get("value") or []
            if f.get("id")
        }


async def _error_code(resp: aiohttp.ClientResponse) -> str:
    """Return the API's error code without echoing anything sensitive."""
    try:
        body = await resp.json(content_type=None)
        return ",".join(e.get("code", "") for e in body.get("errors", [])) or f"HTTP {resp.status}"
    except (aiohttp.ClientError, ValueError, AttributeError):
        return f"HTTP {resp.status}"
