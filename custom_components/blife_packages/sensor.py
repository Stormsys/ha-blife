"""Sensor platform for BLife Packages integration."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorEntity,
    SensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import (
    ATTR_PACKAGES,
    CONF_DEVICE_ID,
    DOMAIN,
    SENSOR_PACKAGES_COUNT,
    SENSOR_LAST_PACKAGE_REF,
)
from .coordinator import BLifePackagesCoordinator, BLifePackagesData, Package


@dataclass(frozen=True, kw_only=True)
class BLifePackagesSensorEntityDescription(SensorEntityDescription):
    """Describe BLife Packages sensor entity."""

    value_fn: Callable[[BLifePackagesData], Any]
    extra_state_attributes_fn: Callable[[BLifePackagesData], dict[str, Any]] | None = (
        None
    )


def get_sensor_descriptions(firstname: str) -> list[BLifePackagesSensorEntityDescription]:
    """Generate sensor descriptions with dynamic naming based on firstname."""

    def newest_ready(data: BLifePackagesData) -> list[Package]:
        """Return the waiting parcels, newest first."""
        return sorted(
            data.ready_packages,
            key=lambda p: p.created_date or datetime.min,
            reverse=True,
        )

    def get_locker_codes(data: BLifePackagesData) -> str | None:
        """Return "<locker> · <unlock code>" for each waiting parcel."""
        ready = newest_ready(data)
        if not ready:
            return None
        value = ", ".join(p.locker_label for p in ready)
        # Home Assistant caps a state at 255 characters.
        return value if len(value) <= 255 else value[:254] + "…"

    def get_locker_attrs(data: BLifePackagesData) -> dict[str, Any]:
        """Return per-parcel locker and unlock code; the reference is only here."""
        ready = newest_ready(data)
        return {
            "parcels": [
                {
                    "locker": p.locker_description,
                    "unlock_code": p.access_code,
                    "ref_number": p.ref_number,
                    "arrived": p.created_date.isoformat() if p.created_date else None,
                }
                for p in ready
            ],
            "last_package": ready[0].to_dict() if ready else None,
        }

    return [
        BLifePackagesSensorEntityDescription(
            key=SENSOR_PACKAGES_COUNT,
            translation_key="packages_ready_to_collect",
            name=f"{firstname} Packages Ready to Collect",
            icon="mdi:package-variant",
            native_unit_of_measurement="packages",
            value_fn=lambda data: data.packages_ready_to_collect,
            extra_state_attributes_fn=lambda data: {
                ATTR_PACKAGES: [p.to_dict() for p in data.ready_packages],
            },
        ),
        BLifePackagesSensorEntityDescription(
            key=SENSOR_LAST_PACKAGE_REF,
            translation_key="last_package_ref_number",
            name=f"{firstname} Parcel Lockers",
            icon="mdi:locker-multiple",
            value_fn=get_locker_codes,
            extra_state_attributes_fn=get_locker_attrs,
        ),
    ]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up BLife Packages sensors based on a config entry."""
    coordinator: BLifePackagesCoordinator = hass.data[DOMAIN][entry.entry_id]

    firstname = entry.data.get("firstname", "User")
    sensor_descriptions = get_sensor_descriptions(firstname)

    async_add_entities(
        BLifePackagesSensor(
            coordinator=coordinator,
            description=description,
            entry=entry,
        )
        for description in sensor_descriptions
    )


class BLifePackagesSensor(
    CoordinatorEntity[BLifePackagesCoordinator], SensorEntity
):
    """Representation of a BLife Packages sensor."""

    entity_description: BLifePackagesSensorEntityDescription
    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BLifePackagesCoordinator,
        description: BLifePackagesSensorEntityDescription,
        entry: ConfigEntry,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        # Entries made before v2.0.0 keep their old device ID so entity IDs stay stable.
        identifier = entry.data.get(CONF_DEVICE_ID) or entry.unique_id or entry.entry_id
        self._attr_unique_id = f"{identifier}_{description.key}"
        
        # Create device info for grouping entities
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, identifier)},
            name=f"BLife Concierge ({entry.data.get('firstname', 'User')})",
            manufacturer="BLife",
            model="Concierge Packages",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> Any:
        """Return the state of the sensor."""
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """Return extra state attributes."""
        if self.entity_description.extra_state_attributes_fn is None:
            return None
        return self.entity_description.extra_state_attributes_fn(self.coordinator.data)

    @property
    def available(self) -> bool:
        """Return if entity is available."""
        return self.coordinator.last_update_success and self.coordinator.data is not None

