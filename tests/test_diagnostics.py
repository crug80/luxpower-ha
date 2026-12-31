"""Tests for LuxPower Inverters diagnostics."""

from importlib.metadata import version
from unittest.mock import MagicMock

from pyluxpower import (
    HoldingState,
    HoldRegister,
    LuxPowerCommandError,
    LuxPowerConnectionError,
    LuxPowerTimeoutError,
)
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.const import CONF_DATALOG, CONF_SERIAL
from custom_components.lxp_inverters.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.components.diagnostics import REDACTED
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import UpdateFailed
from tests.conftest import TEST_DATALOG, TEST_HOST, TEST_SERIAL, build_input_data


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
        assert conn["reconnect_attempts"] == 0
        assert conn["next_reconnect_at"] is None
        assert conn["timeout_count"] == 0
        assert conn["telemetry_consecutive_errors"] == 0
        assert conn["holdings_consecutive_errors"] == 0
        assert conn["last_disconnect_reason"] is None
        assert conn["last_command_error"] is None
        assert conn["unsupported_holding_banks"] == []
        assert conn["last_update_source"] == "polling"
        assert conn["telemetry_last_update_source"] == "polling"
        assert conn["holdings_last_update_source"] == "polling"

        # Telemetry push updates source
        on_input(build_input_data())
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        assert diag["connection"]["last_update_source"] == "push"
        assert diag["connection"]["telemetry_last_update_source"] == "push"

        # Timeout disconnect updates availability, counters, and redacts reason
        mock_client.connected = False
        on_disconnect(
            LuxPowerTimeoutError(
                f"read timeout from {TEST_HOST} ({TEST_SERIAL}/{TEST_DATALOG})"
            )
        )
        await hass.async_block_till_done()
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        conn = diag["connection"]
        assert conn["connected"] is False
        assert conn["telemetry_available"] is False
        assert conn["holdings_available"] is False
        assert conn["timeout_count"] == 1
        assert conn["telemetry_consecutive_errors"] == 1
        assert conn["holdings_consecutive_errors"] == 1
        assert conn["reconnect_attempts"] == 1
        assert isinstance(conn["next_reconnect_at"], str)
        reason = conn["last_disconnect_reason"]
        assert isinstance(reason, str)
        assert REDACTED in reason
        assert TEST_HOST not in reason
        assert TEST_SERIAL not in reason
        assert TEST_DATALOG not in reason

        # Recovery increments reconnect_count and clears active error/backoff state
        await hub.telemetry.async_refresh()
        await hass.async_block_till_done()
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        conn = diag["connection"]
        assert conn["connected"] is True
        assert conn["reconnect_count"] == 1
        assert conn["reconnect_attempts"] == 0
        assert conn["next_reconnect_at"] is None
        assert conn["telemetry_consecutive_errors"] == 0
        assert conn["holdings_consecutive_errors"] == 0
        assert conn["last_disconnect_reason"] == reason
        assert conn["last_update_source"] == "polling"

        # Holdings poll command error tracks separately and redacts serial
        mock_client.read_all_holdings.side_effect = LuxPowerCommandError(
            f"Inverter {TEST_SERIAL} rejected holding read"
        )
        with pytest.raises(UpdateFailed):
            await hub.holdings._async_update_data()
        mock_client.read_all_holdings.side_effect = None
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        conn = diag["connection"]
        assert conn["telemetry_consecutive_errors"] == 0
        assert conn["holdings_consecutive_errors"] == 1
        cmd_err = conn["last_command_error"]
        assert isinstance(cmd_err, str)
        assert REDACTED in cmd_err
        assert TEST_SERIAL not in cmd_err

        # Telemetry push does NOT clear holdings_consecutive_errors
        on_input(build_input_data())
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        conn = diag["connection"]
        assert conn["telemetry_consecutive_errors"] == 0
        assert conn["holdings_consecutive_errors"] == 1

        # Failed write command increments holdings_consecutive_errors & redacts host
        mock_client.write_holding.side_effect = LuxPowerCommandError(
            f"Write failed on {TEST_HOST}"
        )
        with pytest.raises(HomeAssistantError):
            await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        mock_client.write_holding.side_effect = None
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        conn = diag["connection"]
        assert conn["holdings_consecutive_errors"] == 2
        cmd_err = conn["last_command_error"]
        assert isinstance(cmd_err, str)
        assert REDACTED in cmd_err
        assert TEST_HOST not in cmd_err

        # Holding push updates source and resets holdings_consecutive_errors
        on_holding({21: 256})
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        assert diag["connection"]["last_update_source"] == "push"
        assert diag["connection"]["holdings_last_update_source"] == "push"
        assert diag["connection"]["holdings_consecutive_errors"] == 0

        # Telemetry transport poll failure schedules hub reconnect backoff
        mock_client.poll_inputs.side_effect = LuxPowerConnectionError(
            f"Lost connection to {TEST_HOST}"
        )
        with pytest.raises(UpdateFailed) as exc_info:
            await hub.telemetry._async_update_data()
        assert exc_info.value.retry_after is None
        assert hub.is_reconnect_scheduled is True
        mock_client.poll_inputs.side_effect = None
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        conn = diag["connection"]
        assert conn["telemetry_consecutive_errors"] == 1
        assert conn["reconnect_attempts"] == 1
        assert isinstance(conn["next_reconnect_at"], str)
        assert TEST_HOST not in conn["last_disconnect_reason"]

        # Recovery clears next_reconnect_at and reconnect_attempts
        await hub.telemetry.async_refresh()
        await hass.async_block_till_done()
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        conn = diag["connection"]
        assert conn["telemetry_consecutive_errors"] == 0
        assert conn["reconnect_attempts"] == 0
        assert conn["next_reconnect_at"] is None

        # Unsupported holding banks are exported sorted
        mock_client.unsupported_holding_banks = frozenset({200, 160})
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        assert diag["connection"]["unsupported_holding_banks"] == [160, 200]

        # Write command updates holdings_last_update_source to command
        await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        diag = await async_get_config_entry_diagnostics(hass, mock_config_entry)
        assert diag["connection"]["holdings_last_update_source"] == "command"
    finally:
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()
