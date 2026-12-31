"""Tests for LuxPower Inverters diagnostics."""

from importlib.metadata import version
from unittest.mock import MagicMock

from pyluxpower import HoldingState, HoldRegister, LuxPowerTimeoutError
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.const import CONF_DATALOG, CONF_SERIAL
from custom_components.lxp_inverters.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.components.diagnostics import REDACTED
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from tests.conftest import build_input_data


async def test_diagnostics_redaction(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test diagnostics export includes model/data and redacts host/serials."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    entry_data = diag["entry"]["data"]
    assert entry_data[CONF_HOST] == REDACTED
    assert entry_data[CONF_DATALOG] == REDACTED
    assert entry_data[CONF_SERIAL] == REDACTED

    assert diag["library"]["pyluxpower_version"] == version("pyluxpower")
    assert diag["model"]["model_id"] == "lxp_6k_hybrid"
    assert diag["data"]["inputs"]["soc"] == 29
    assert "21" in diag["data"]["holding_registers"]
    assert diag["data"]["invalid_time_slots"] == {}

    # Invalid raw time-slot registers are surfaced in diagnostics
    hub = mock_config_entry.runtime_data
    hub.holdings.async_set_updated_data(HoldingState({68: 0xFFFF, 69: 0xFFFF}))
    await hass.async_block_till_done()
    diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
    invalid = diag["data"]["invalid_time_slots"]
    assert invalid["ac_charge_slot_1"]["registers"] == [0xFFFF, 0xFFFF]
    assert invalid["ac_charge_slot_1"]["error"]


async def test_diagnostics_runtime_connection_metrics(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test diagnostics tracks connection state, timestamps, counters, and sources."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    on_input = mock_client.init_kwargs["on_input_data"]
    on_holding = mock_client.init_kwargs["on_holding_update"]
    on_disconnect = mock_client.init_kwargs["on_disconnect"]

    try:
        # Initial state after setup polls
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        conn = diag["connection"]
        assert conn["connected"] is True
        assert conn["telemetry_available"] is True
        assert conn["holdings_available"] is True
        assert isinstance(conn["last_packet_at"], str)
        assert isinstance(conn["last_poll_at"], str)
        assert isinstance(conn["last_telemetry_poll_at"], str)
        assert isinstance(conn["last_holdings_poll_at"], str)
        assert conn["reconnect_count"] == 0
        assert conn["timeout_count"] == 0
        assert conn["consecutive_errors"] == 0
        assert conn["last_update_source"] == "polling"
        assert conn["telemetry_last_update_source"] == "polling"
        assert conn["holdings_last_update_source"] == "polling"

        # Telemetry push updates source
        on_input(build_input_data())
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        assert diag["connection"]["last_update_source"] == "push"
        assert diag["connection"]["telemetry_last_update_source"] == "push"

        # Timeout disconnect updates availability and error/timeout counters
        mock_client.connected = False
        on_disconnect(LuxPowerTimeoutError("read timeout"))
        await hass.async_block_till_done()
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        conn = diag["connection"]
        assert conn["connected"] is False
        assert conn["telemetry_available"] is False
        assert conn["holdings_available"] is False
        assert conn["timeout_count"] == 1
        assert conn["consecutive_errors"] == 1

        # Recovery increments reconnect_count and resets consecutive_errors
        await hub.telemetry.async_refresh()
        await hass.async_block_till_done()
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        conn = diag["connection"]
        assert conn["connected"] is True
        assert conn["reconnect_count"] == 1
        assert conn["consecutive_errors"] == 0
        assert conn["last_update_source"] == "polling"

        # Holding push updates source
        on_holding({21: 256})
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        assert diag["connection"]["last_update_source"] == "push"
        assert diag["connection"]["holdings_last_update_source"] == "push"

        # Write command updates holdings_last_update_source to command
        await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        assert diag["connection"]["holdings_last_update_source"] == "command"
    finally:
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()
