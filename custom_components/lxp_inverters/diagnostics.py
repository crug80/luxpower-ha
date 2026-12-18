"""Diagnostics support for LuxPower Inverters."""

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from . import LuxPowerConfigEntry
from .const import CONF_DATALOG, CONF_SERIAL

TO_REDACT = {CONF_HOST, CONF_DATALOG, CONF_SERIAL}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: LuxPowerConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry with sensitive fields redacted."""
    coordinator = entry.runtime_data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "model": {
            "model_id": coordinator.model.model_id,
            "display_name": coordinator.model.display_name,
            "capabilities": asdict(coordinator.model.capabilities),
        },
        "data": {
            "inputs": asdict(coordinator.data.inputs),
            "holding_registers": {
                str(reg): val
                for reg, val in sorted(coordinator.data.holdings.registers.items())
            },
        },
    }
