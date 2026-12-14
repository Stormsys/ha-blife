"""Tests for setup, sensors and the v1 -> v2 migration."""

from __future__ import annotations

from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.blife_packages.const import DOMAIN

from .conftest import USER_ID, mock_api

OLD_DEVICE_ID = "old-device-id-0001"


def _v1_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        version=1,
        unique_id=OLD_DEVICE_ID,
        title="BLife - Alex",
        data={
            "username": "resident@example.com",
            "password": "pw",
            "device_id": OLD_DEVICE_ID,
            "firstname": "Alex",
            "token": "old-backend-token",
        },
    )


async def test_v1_entry_migrates_and_keeps_entity_ids(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """An entry from the old backend upgrades in place with the same entities."""
    mock_api(aioclient_mock)
    entry = _v1_entry()
    entry.add_to_hass(hass)
    registry = er.async_get(hass)
    old = registry.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{OLD_DEVICE_ID}_packages_ready_to_collect",
        config_entry=entry,
        suggested_object_id="alex_packages_ready_to_collect",
    )

    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.LOADED
    assert entry.version == 2
    assert "token" not in entry.data
    assert entry.data["device_id"] == OLD_DEVICE_ID

    state = hass.states.get(old.entity_id)
    assert state is not None
    assert state.state == "1"
    package = state.attributes["packages"][0]
    assert package["ref_number"] == "700002"
    assert package["code"] == "123456"
    assert package["access_code"] == "123456"
    assert package["latest_action"] == "pending"
    assert package["courier_name"] == "Test Courier"
    assert package["tracking_number"] == "TRK000"
    assert package["locker_description"] == "Blue 5"
    assert package["locker"] == "Blue 5"
    assert package["unlock_code"] == "123456"
    assert package["addressed_to_unit"] == "TEST - 1.01"

    last_ref = registry.async_get_entity_id(
        "sensor", DOMAIN, f"{OLD_DEVICE_ID}_last_package_ref_number"
    )
    assert last_ref is not None
    code_state = hass.states.get(last_ref)
    assert code_state.state == "Blue 5 · 123456"
    assert code_state.attributes["parcels"] == [
        {
            "locker": "Blue 5",
            "unlock_code": "123456",
            "ref_number": "700002",
            "arrived": "2026-12-13T09:30:00+00:00",
        }
    ]


async def test_new_entry_uses_user_id(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Entries created on v2 key their entities on the BLife user ID."""
    mock_api(aioclient_mock)
    entry = MockConfigEntry(
        domain=DOMAIN,
        version=2,
        unique_id=USER_ID,
        data={"username": "resident@example.com", "password": "pw", "firstname": "Alex"},
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    registry = er.async_get(hass)
    assert registry.async_get_entity_id(
        "sensor", DOMAIN, f"{USER_ID}_packages_ready_to_collect"
    )


async def test_rejected_login_starts_reauth(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    """Old credentials that the new backend rejects lead to a re-auth prompt."""
    mock_api(aioclient_mock, login_status=400)
    entry = _v1_entry()
    entry.add_to_hass(hass)

    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]
