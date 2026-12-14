"""Tests for the BLife API client."""

from __future__ import annotations

from http import HTTPStatus

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from custom_components.blife_packages.api import BLifeApiClient, BLifeAuthError

from .conftest import API, AUTH, PACKAGES_RESPONSE, USER_ID, make_token, mock_api


async def test_login_reads_user_and_api_host(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Login stores the user ID from the token and the client's API host."""
    mock_api(aioclient_mock)
    client = BLifeApiClient(async_get_clientsession(hass), "a@example.com", "pw")
    await client.async_login()

    assert client.user_id == USER_ID
    assert client.api_base == API
    method, url, body, _ = aioclient_mock.mock_calls[0]
    assert str(url) == f"{AUTH}/api/login-user"
    assert body == {"email": "a@example.com", "password": "pw"}


async def test_login_rejected(hass: HomeAssistant, aioclient_mock: AiohttpClientMocker) -> None:
    """A 400 from login means wrong email or password."""
    mock_api(aioclient_mock, login_status=400)
    client = BLifeApiClient(async_get_clientsession(hass), "a@example.com", "bad")
    with pytest.raises(BLifeAuthError):
        await client.async_login()


async def test_packages_query_filters_by_user(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """The GraphQL query asks for this user's packages."""
    mock_api(aioclient_mock)
    client = BLifeApiClient(async_get_clientsession(hass), "a@example.com", "pw")
    nodes = await client.async_get_packages()

    assert [n["reference"] for n in nodes] == [700002, 700001]
    query_call = next(c for c in aioclient_mock.mock_calls if str(c[1]) == f"{API}/query")
    assert USER_ID in query_call[2]["query"]
    assert query_call[3]["Authorization"] == f"Bearer {make_token()}"


async def test_expired_token_logs_in_again(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """A 401 triggers one new login and a retry."""
    calls = {"query": 0}

    async def query(method, url, data):
        calls["query"] += 1
        if calls["query"] == 1:
            return AiohttpClientMockResponse(method, url, status=HTTPStatus.UNAUTHORIZED)
        return AiohttpClientMockResponse(method, url, json=PACKAGES_RESPONSE)

    aioclient_mock.post(f"{API}/query", side_effect=query)
    mock_api(aioclient_mock)
    client = BLifeApiClient(async_get_clientsession(hass), "a@example.com", "pw")

    nodes = await client.async_get_packages()

    assert len(nodes) == 2
    logins = [c for c in aioclient_mock.mock_calls if str(c[1]).endswith("/api/login-user")]
    assert len(logins) == 2


async def test_token_rejected_twice_is_auth_error(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """If a fresh token is also rejected, report an auth error."""
    aioclient_mock.post(f"{API}/query", status=HTTPStatus.UNAUTHORIZED)
    mock_api(aioclient_mock)
    client = BLifeApiClient(async_get_clientsession(hass), "a@example.com", "pw")
    with pytest.raises(BLifeAuthError):
        await client.async_get_packages()
