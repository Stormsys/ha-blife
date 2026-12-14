"""The BLife Concierge Packages integration."""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

from .const import DOMAIN
from .coordinator import BLifePackagesCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up BLife Packages from a config entry."""
    coordinator = BLifePackagesCoordinator(hass, entry)

    # Fetch initial data
    await coordinator.async_config_entry_first_refresh()

    # Store coordinator for platform setup
    hass.data.setdefault(DOMAIN, {})
    hass.data[DOMAIN][entry.entry_id] = coordinator

    # Set up platforms
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)

    return True


async def async_migrate_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Migrate an entry from the old BLife backend (v1) to the Spike backend (v2).

    The email, password, first name and device ID are kept, so entity and device
    IDs do not change. The old backend's session token is dropped: it is useless
    against the new API. If the saved username is not the account email, the
    first refresh fails with an auth error and Home Assistant asks to re-enter it.
    """
    if entry.version > 2:
        # Downgrade from a future version: refuse rather than guess.
        return False

    if entry.version == 1:
        data = {k: v for k, v in entry.data.items() if k != "token"}
        hass.config_entries.async_update_entry(entry, data=data, version=2)
        _LOGGER.info("Migrated BLife entry %s to version 2", entry.entry_id)

    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    if unload_ok := await hass.config_entries.async_unload_platforms(entry, PLATFORMS):
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Reload config entry."""
    await async_unload_entry(hass, entry)
    await async_setup_entry(hass, entry)

