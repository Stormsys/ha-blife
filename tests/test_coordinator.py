"""Tests for turning API records into packages."""

from __future__ import annotations

from custom_components.blife_packages.coordinator import build_package

NODE = {
    "id": "aaaaaaaa-0000-4000-8000-000000000009",
    "reference": 700009,
    "createdDate": "2026-12-13T09:30:00.000Z",
    "collectedDate": None,
}


def test_pending_is_ready() -> None:
    """A pending package waits for collection."""
    package = build_package({**NODE, "status": "pending"}, {}, {})
    assert package.is_ready
    # The reference is not a collection code: without an unlock code, code is empty.
    assert package.to_dict()["code"] is None
    assert package.to_dict()["ref_number"] == "700009"
    assert package.locker_label == "Locker not assigned yet"


def test_collected_and_archived_are_not_ready() -> None:
    """Finished packages are not counted."""
    assert not build_package({**NODE, "status": "collected"}, {}, {}).is_ready
    assert not build_package({**NODE, "status": "archived"}, {}, {}).is_ready
    archived = build_package({**NODE, "status": "pending"}, {"isArchived": True}, {})
    assert not archived.is_ready


def test_unexpected_status_still_counts() -> None:
    """A status name we have not seen yet is treated as waiting, not dropped."""
    package = build_package({**NODE, "status": "AwaitingCollection"}, {}, {})
    assert package.is_ready
    assert package.latest_action == "awaitingcollection"
