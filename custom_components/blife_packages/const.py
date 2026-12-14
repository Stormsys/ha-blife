"""Constants for the BLife Packages integration."""

from datetime import timedelta
from typing import Final

DOMAIN: Final = "blife_packages"

# Configuration keys
CONF_USERNAME: Final = "username"
CONF_PASSWORD: Final = "password"
# Only present on entries created before v2.0.0 (the old BLife backend). Kept so
# existing entity and device IDs stay stable; new entries use the account's user ID.
CONF_DEVICE_ID: Final = "device_id"
CONF_FIRSTNAME: Final = "firstname"

# API Configuration (BLife now runs on the Spike platform)
AUTH_BASE_URL: Final = "https://auth.spikeglobal.io"
DEFAULT_API_HOST: Final = "ballymore.spikeglobal.io"
SPIKE_ORIGIN: Final = "mobile"
SPIKE_METADATA: Final = "c:ballymore.blife|os:HomeAssistant|av:2.1.0"
PACKAGES_PAGE_SIZE: Final = 50
DEFAULT_SCAN_INTERVAL: Final = timedelta(minutes=5)

# Package statuses reported by the API
STATUS_PENDING: Final = "pending"
STATUS_COLLECTED: Final = "collected"
STATUS_ARCHIVED: Final = "archived"

# Sensor types
SENSOR_PACKAGES_COUNT: Final = "packages_ready_to_collect"
SENSOR_LAST_PACKAGE_REF: Final = "last_package_ref_number"

# Attributes
ATTR_PACKAGES: Final = "packages"
ATTR_PACKAGE_ID: Final = "package_id"
ATTR_PACKAGE_CODE: Final = "code"
ATTR_PACKAGE_DESCRIPTION: Final = "description"
ATTR_PACKAGE_ARRIVED_AT: Final = "arrived_at"
ATTR_PACKAGE_STATUS: Final = "status"
ATTR_FIRSTNAME: Final = "firstname"
