"""Data coordinator for BLife Packages integration."""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import BLifeApiClient, BLifeAuthError, BLifeError
from .const import (
    CONF_FIRSTNAME,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    STATUS_ARCHIVED,
    STATUS_COLLECTED,
)

_LOGGER = logging.getLogger(__name__)

# Only "pending" has been seen for waiting packages, so treat anything that is not
# finished as waiting rather than silently missing a differently named status.
FINISHED_STATUSES = frozenset({STATUS_COLLECTED, STATUS_ARCHIVED})


def parse_datetime(value: Any) -> datetime | None:
    """Parse an ISO 8601 timestamp from the API."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


@dataclass
class Package:
    """Representation of a package."""

    package_id: str
    ref_number: str  # The package reference shown in the BLife app
    is_collection_required: bool
    latest_action: str  # The package status: pending, collected or archived
    created_date: datetime | None = None
    latest_action_date: datetime | None = None
    addressed_to_unit: str | None = None
    sender_name: str | None = None
    courier_name: str | None = None
    internal_number: str | None = None
    access_code: str | None = None  # The code that unlocks the parcel's locker
    collected_date: datetime | None = None
    tracking_number: str | None = None
    locker_description: str | None = None

    @property
    def locker_label(self) -> str:
        """Return "<locker> · <unlock code>", e.g. "Blue 5 · 123456"."""
        parts = [part for part in (self.locker_description, self.access_code) if part]
        return " · ".join(parts) or "Locker not assigned yet"

    @property
    def is_ready(self) -> bool:
        """Return True if the package is waiting to be collected."""
        return self.latest_action not in FINISHED_STATUSES and self.created_date is not None

    def to_dict(self) -> dict[str, Any]:
        """Convert package to dictionary for attributes."""
        return {
            "package_id": self.package_id,
            "ref_number": self.ref_number,
            "code": self.access_code,
            "access_code": self.access_code,
            "locker": self.locker_description,
            "unlock_code": self.access_code,
            "is_collection_required": self.is_collection_required,
            "latest_action": self.latest_action,
            "created_date": self.created_date.isoformat() if self.created_date else None,
            "latest_action_date": (
                self.latest_action_date.isoformat() if self.latest_action_date else None
            ),
            "collected_date": (
                self.collected_date.isoformat() if self.collected_date else None
            ),
            "addressed_to_unit": self.addressed_to_unit,
            "sender_name": self.sender_name,
            "courier_name": self.courier_name,
            "internal_number": self.internal_number,
            "tracking_number": self.tracking_number,
            "locker_description": self.locker_description,
        }


@dataclass
class BLifePackagesData:
    """Data class for BLife packages state."""

    firstname: str
    packages: list[Package] = field(default_factory=list)
    last_updated: datetime | None = None

    @property
    def ready_packages(self) -> list[Package]:
        """Return the packages waiting to be collected."""
        return [p for p in self.packages if p.is_ready]

    @property
    def packages_ready_to_collect(self) -> int:
        """Return count of packages ready to collect."""
        return len(self.ready_packages)

    @property
    def packages_list(self) -> list[dict[str, Any]]:
        """Return list of packages as dictionaries."""
        return [p.to_dict() for p in self.packages]


def build_package(node: dict[str, Any], detail: dict[str, Any], fields: dict[str, str]) -> Package:
    """Build a Package from a list node plus (optional) detail record."""
    status = str(detail.get("status") or node.get("status") or "unknown").lower()
    if detail.get("isArchived"):
        status = STATUS_ARCHIVED
    created = parse_datetime(detail.get("createdDate") or node.get("createdDate"))
    collected = parse_datetime(detail.get("collectedDate") or node.get("collectedDate"))

    custom: dict[str, Any] = {}
    for value in detail.get("customFieldValues") or []:
        name = fields.get(value.get("customFieldId", ""))
        if name:
            custom[name] = value.get("value")

    reference = detail.get("reference", node.get("reference"))
    unit = detail.get("unit") or {}
    return Package(
        package_id=str(node.get("id") or detail.get("id") or ""),
        ref_number="" if reference is None else str(reference),
        is_collection_required=status not in FINISHED_STATUSES,
        latest_action=status,
        created_date=created,
        latest_action_date=collected or created,
        collected_date=collected,
        addressed_to_unit=unit.get("unitNumber"),
        courier_name=custom.get("courierName"),
        tracking_number=custom.get("trackingNo"),
        locker_description=custom.get("lockerDescription"),
        access_code=detail.get("accessCode"),
    )


class BLifePackagesCoordinator(DataUpdateCoordinator[BLifePackagesData]):
    """Coordinator for fetching BLife packages data."""

    config_entry: ConfigEntry

    def __init__(
        self,
        hass: HomeAssistant,
        config_entry: ConfigEntry,
    ) -> None:
        """Initialize the coordinator."""
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=DEFAULT_SCAN_INTERVAL,
            config_entry=config_entry,
        )
        self.firstname = config_entry.data.get(CONF_FIRSTNAME, "User")
        self.client = BLifeApiClient(
            async_get_clientsession(hass),
            config_entry.data[CONF_USERNAME],
            config_entry.data[CONF_PASSWORD],
        )
        self._fields: dict[str, str] | None = None

    async def _async_update_data(self) -> BLifePackagesData:
        """Fetch data from API."""
        try:
            return await self._fetch_packages_data()
        except BLifeAuthError as err:
            raise ConfigEntryAuthFailed(
                "BLife rejected the saved email or password"
            ) from err
        except BLifeError as err:
            raise UpdateFailed(f"Error fetching packages data: {err}") from err

    async def _fetch_packages_data(self) -> BLifePackagesData:
        """Fetch packages, with full details for the ones still waiting."""
        nodes = await self.client.async_get_packages()

        packages: list[Package] = []
        for node in nodes:
            detail: dict[str, Any] = {}
            if str(node.get("status", "")).lower() not in FINISHED_STATUSES:
                detail = await self._async_get_detail(str(node.get("id", "")))
            packages.append(build_package(node, detail, self._fields or {}))

        return BLifePackagesData(
            firstname=self.firstname,
            packages=packages,
            last_updated=datetime.now(),
        )

    async def _async_get_detail(self, package_id: str) -> dict[str, Any]:
        """Return a package's detail; missing details are not fatal."""
        if self._fields is None:
            try:
                self._fields = await self.client.async_get_delivery_fields()
            except BLifeAuthError:
                raise
            except BLifeError as err:
                _LOGGER.debug("Could not fetch delivery field names: %s", err)
        try:
            return await self.client.async_get_package_detail(package_id)
        except BLifeAuthError:
            raise
        except BLifeError as err:
            _LOGGER.debug("Could not fetch details for package %s: %s", package_id, err)
            return {}
