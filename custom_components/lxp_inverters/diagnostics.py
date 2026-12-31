"""Diagnostics support for LuxPower Inverters."""

from dataclasses import asdict
from datetime import datetime
from importlib.metadata import version
from typing import Any

from pyluxpower import TIME_SLOT_REGISTERS, HoldingState, LuxPowerProtocolError

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant

from . import LuxPowerConfigEntry
from .const import CONF_DATALOG, CONF_SERIAL
from .coordinator import LuxPowerHub

TO_REDACT = {CONF_HOST, CONF_DATALOG, CONF_SERIAL}


def _format_dt(value: datetime | None) -> str | None:
    return value.isoformat() if value is not None else None


def _redact_text(value: str | None, hub: LuxPowerHub) -> str | None:
    """Redact sensitive identifiers embedded in runtime error messages."""
    if value is None:
        return None
    redacted = value
    for secret in (hub.host, hub.datalog, hub.serial):
        if secret:
            redacted = redacted.replace(secret, REDACTED)
    return redacted


def _invalid_time_slots(holdings: HoldingState) -> dict[str, dict[str, Any]]:
    """Report time slots whose raw holding registers cannot be decoded."""
    invalid: dict[str, dict[str, Any]] = {}
    for (slot_type, slot_index), base_reg in TIME_SLOT_REGISTERS.items():
        try:
            holdings.get_time_slot(slot_type, slot_index)
        except (LuxPowerProtocolError, ValueError) as err:
            invalid[f"{slot_type.value}_slot_{slot_index}"] = {
                "registers": [
                    holdings.get(base_reg),
                    holdings.get(base_reg + 1),
                ],
                "error": str(err),
            }
    return invalid


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: LuxPowerConfigEntry
) -> dict[str, Any]:
    """Return diagnostics for a config entry with sensitive fields redacted."""
    hub = entry.runtime_data
    return {
        "entry": {
            "data": async_redact_data(dict(entry.data), TO_REDACT),
            "options": dict(entry.options),
        },
        "library": {
            "pyluxpower_version": version("pyluxpower"),
        },
        "model": {
            "model_id": hub.model.model_id,
            "display_name": hub.model.display_name,
            "capabilities": asdict(hub.model.capabilities),
        },
        "connection": {
            "connected": bool(hub.client.connected),
            "telemetry_available": hub.telemetry.last_update_success,
            "holdings_available": hub.holdings.last_update_success,
            "last_packet_at": _format_dt(hub.last_packet_at),
            "last_poll_at": _format_dt(hub.last_poll_at),
            "last_telemetry_poll_at": _format_dt(hub.last_telemetry_poll_at),
            "last_holdings_poll_at": _format_dt(hub.last_holdings_poll_at),
            "reconnect_count": hub.reconnect_count,
            "reconnect_attempts": hub.reconnect_attempts,
            "next_reconnect_at": _format_dt(hub.next_reconnect_at),
            "timeout_count": hub.timeout_count,
            "telemetry_consecutive_errors": hub.telemetry_consecutive_errors,
            "holdings_consecutive_errors": hub.holdings_consecutive_errors,
            "last_disconnect_reason": _redact_text(hub.last_disconnect_reason, hub),
            "last_command_error": _redact_text(hub.last_command_error, hub),
            "unsupported_holding_banks": sorted(
                getattr(hub.client, "unsupported_holding_banks", ())
            ),
            "last_update_source": hub.last_update_source,
            "telemetry_last_update_source": hub.telemetry_last_update_source,
            "holdings_last_update_source": hub.holdings_last_update_source,
        },
        "data": {
            "inputs": asdict(hub.telemetry.data),
            "holding_registers": {
                str(reg): val
                for reg, val in sorted(hub.holdings.data.registers.items())
            },
            "invalid_time_slots": _invalid_time_slots(hub.holdings.data),
        },
    }
