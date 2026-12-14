"""Tests for the locker / unlock code sensor."""

from __future__ import annotations

from datetime import UTC, datetime

from custom_components.blife_packages.coordinator import BLifePackagesData, Package
from custom_components.blife_packages.sensor import get_sensor_descriptions


def _package(ref: str, day: int, locker: str | None, code: str | None, status: str = "pending") -> Package:
    return Package(
        package_id=f"id-{ref}",
        ref_number=ref,
        is_collection_required=status == "pending",
        latest_action=status,
        created_date=datetime(2026, 12, day, 9, 0, tzinfo=UTC),
        locker_description=locker,
        access_code=code,
    )


def _locker_sensor():
    return next(d for d in get_sensor_descriptions("Alex") if d.key == "last_package_ref_number")


def test_several_parcels_join_newest_first() -> None:
    """Each waiting parcel shows "<locker> · <code>", newest first."""
    data = BLifePackagesData(
        firstname="Alex",
        packages=[
            _package("1", 10, "Red 6", "111111"),
            _package("2", 12, "Blue 5", "222222"),
            _package("3", 11, "Green 1", "333333", status="collected"),
        ],
    )
    sensor = _locker_sensor()
    assert sensor.value_fn(data) == "Blue 5 · 222222, Red 6 · 111111"
    parcels = sensor.extra_state_attributes_fn(data)["parcels"]
    assert [(p["locker"], p["unlock_code"], p["ref_number"]) for p in parcels] == [
        ("Blue 5", "222222", "2"),
        ("Red 6", "111111", "1"),
    ]


def test_partial_and_missing_locker_details() -> None:
    """Missing parts are left out instead of showing the reference."""
    data = BLifePackagesData(
        firstname="Alex",
        packages=[
            _package("1", 10, None, "111111"),
            _package("2", 11, "Red 6", None),
            _package("3", 12, None, None),
        ],
    )
    assert _locker_sensor().value_fn(data) == "Locker not assigned yet, Red 6, 111111"


def test_no_waiting_parcels() -> None:
    """With nothing waiting the sensor has no value and no parcels."""
    data = BLifePackagesData(firstname="Alex", packages=[_package("1", 10, "Red 6", "1", "collected")])
    sensor = _locker_sensor()
    assert sensor.value_fn(data) is None
    assert sensor.extra_state_attributes_fn(data) == {"parcels": [], "last_package": None}


def test_state_fits_home_assistant_limit() -> None:
    """Many parcels never exceed the 255-character state limit."""
    data = BLifePackagesData(
        firstname="Alex",
        packages=[_package(str(i), 1 + i % 28, f"Locker {i}", "123456") for i in range(40)],
    )
    assert len(_locker_sensor().value_fn(data)) <= 255
