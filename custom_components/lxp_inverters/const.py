"""Constants for the LuxPower Inverters integration."""

from pyluxpower import DEFAULT_PORT as LIBRARY_DEFAULT_PORT, LXP6KHybridModel

from homeassistant.const import Platform

DOMAIN = "lxp_inverters"

CONF_DATALOG = "datalog"
CONF_SERIAL = "serial"
CONF_MODEL = "model"
CONF_HEARTBEATS = "heartbeats"

DEFAULT_PORT = LIBRARY_DEFAULT_PORT
DEFAULT_MODEL = LXP6KHybridModel.model_id
DEFAULT_HEARTBEATS = True
DEFAULT_SCAN_INTERVAL = 30
DEFAULT_HOLDINGS_SCAN_INTERVAL = 300
RECONNECT_BACKOFF_INITIAL = 10
RECONNECT_BACKOFF_MAX = 300
MIN_SCAN_INTERVAL = 5
MAX_SCAN_INTERVAL = 3600
CONNECT_TIMEOUT = 10.0

PLATFORMS: list[Platform] = [
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NUMBER,
    Platform.SENSOR,
    Platform.SWITCH,
    Platform.TEXT,
]
