"""Shared fixtures. All data here is made up; none of it is a real account."""

from __future__ import annotations

import base64
import json
from typing import Any

import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

AUTH = "https://auth.spikeglobal.io"
API = "https://api-ballymore.spikeglobal.io"
USER_ID = "11111111-2222-4333-8444-555555555555"
CLIENT_ID = "99999999-8888-4777-8666-555555555555"
PENDING_ID = "aaaaaaaa-0000-4000-8000-000000000001"
COLLECTED_ID = "aaaaaaaa-0000-4000-8000-000000000002"
COURIER_FIELD = "cccccccc-0000-4000-8000-000000000001"
TRACKING_FIELD = "cccccccc-0000-4000-8000-000000000002"
LOCKER_FIELD = "cccccccc-0000-4000-8000-000000000003"


def make_token(user_id: str = USER_ID) -> str:
    """Build an unsigned JWT with the claims the integration reads."""

    def b64(obj: dict[str, Any]) -> str:
        return base64.urlsafe_b64encode(json.dumps(obj).encode()).decode().rstrip("=")

    claims = {
        "userId": user_id,
        "email": "resident@example.com",
        "x-spike-origin": "mobile",
        "x-spike-client-id": CLIENT_ID,
        "x-spike-role": "Contact",
        "exp": 4102444800,
        "iss": "spike",
        "aud": "spike",
    }
    return f"{b64({'alg': 'HS256', 'typ': 'JWT'})}.{b64(claims)}.signature"


PACKAGES_RESPONSE = {
    "data": {
        "packages": {
            "nodes": [
                {
                    "id": PENDING_ID,
                    "reference": 700002,
                    "status": "pending",
                    "createdDate": "2026-12-13T09:30:00.000Z",
                    "collectedDate": None,
                },
                {
                    "id": COLLECTED_ID,
                    "reference": 700001,
                    "status": "collected",
                    "createdDate": "2026-12-10T08:00:00.000Z",
                    "collectedDate": "2026-12-10T18:00:00.000Z",
                },
            ],
            "pageInfo": {"endCursor": "MQ==", "hasNextPage": False},
            "totalCount": 2,
        }
    }
}

DETAIL_RESPONSE = {
    "value": {
        "id": PENDING_ID,
        "createdDate": "2026-12-13T09:30:00.000+00:00",
        "reference": 700002,
        "status": "pending",
        "isArchived": False,
        "accessCode": "123456",
        "collectedDate": None,
        "unit": {"unitNumber": "TEST - 1.01"},
        "customFieldValues": [
            {"id": "x1", "customFieldId": COURIER_FIELD, "value": "Test Courier"},
            {"id": "x2", "customFieldId": TRACKING_FIELD, "value": "TRK000"},
            {"id": "x3", "customFieldId": LOCKER_FIELD, "value": "Shelf 1"},
        ],
    },
    "count": 1,
    "total": 1,
}

FIELDS_RESPONSE = {
    "value": [
        {"id": COURIER_FIELD, "fieldName": "courierName", "name": "Courier Name"},
        {"id": TRACKING_FIELD, "fieldName": "trackingNo", "name": "Tracking No"},
        {"id": LOCKER_FIELD, "fieldName": "lockerDescription", "name": "Locker"},
    ]
}


def mock_api(aioclient_mock: AiohttpClientMocker, *, login_status: int = 200) -> None:
    """Register a working BLife API."""
    if login_status == 200:
        aioclient_mock.post(
            f"{AUTH}/api/login-user",
            json={
                "value": {
                    "token": make_token(),
                    "type": "Bearer",
                    "expiresOn": "2027-01-13T12:00:00.0000000+00:00",
                },
                "count": 1,
                "total": 1,
            },
        )
    else:
        aioclient_mock.post(
            f"{AUTH}/api/login-user",
            status=login_status,
            json={"errors": [{"code": "Authentication.InvalidEmailOrPassword"}]},
        )
    aioclient_mock.get(
        f"{AUTH}/api/user-access",
        json={"value": {"clients": [{"clientId": CLIENT_ID, "apiUrl": "ballymore.spikeglobal.io"}]}},
    )
    aioclient_mock.get(
        f"{API}/v1/account/info", json={"value": {"firstName": "Alex", "surname": "Example"}}
    )
    aioclient_mock.post(f"{API}/query", json=PACKAGES_RESPONSE)
    aioclient_mock.get(f"{API}/mobile/v1/delivery/{PENDING_ID}", json=DETAIL_RESPONSE)
    aioclient_mock.get(f"{API}/v1/data-management/custom-fields/delivery", json=FIELDS_RESPONSE)


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load custom_components/blife_packages."""
