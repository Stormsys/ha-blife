"""Tests for the config flow."""

from __future__ import annotations

from homeassistant import config_entries
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.blife_packages.const import DOMAIN

from .conftest import USER_ID, mock_api


async def test_user_flow_creates_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Email and password create an entry keyed on the BLife user."""
    mock_api(aioclient_mock)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": " resident@example.com ", "password": "pw"}
    )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "BLife - Alex"
    assert result["data"] == {
        "username": "resident@example.com",
        "password": "pw",
        "firstname": "Alex",
    }
    assert result["result"].unique_id == USER_ID


async def test_user_flow_invalid_auth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Wrong credentials show an error instead of creating an entry."""
    mock_api(aioclient_mock, login_status=400)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": config_entries.SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "resident@example.com", "password": "bad"}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "invalid_auth"}


async def test_reauth_updates_credentials(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Re-auth saves the new email and password and keeps the device ID."""
    mock_api(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        unique_id="old-device-id-0001",
        data={
            "username": "old-username",
            "password": "old",
            "device_id": "old-device-id-0001",
            "firstname": "Alex",
        },
    )
    entry.add_to_hass(hass)

    result = await entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"username": "resident@example.com", "password": "new"}
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert entry.data["username"] == "resident@example.com"
    assert entry.data["password"] == "new"
    assert entry.data["device_id"] == "old-device-id-0001"
