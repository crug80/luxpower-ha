"""Tests for LuxPowerCoordinator."""

from datetime import datetime
from unittest.mock import MagicMock

from pyluxpower import HoldRegister, LuxPowerCommandError, TimeSlot, TimeSlotType
import pytest

from custom_components.lxp_inverters.coordinator import LuxPowerCoordinator
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import UpdateFailed
from tests.conftest import (
    TEST_DATALOG,
    TEST_HOST,
    TEST_MODEL,
    TEST_PORT,
    TEST_SERIAL,
    build_input_data,
)


async def test_coordinator_polling_and_push_callbacks(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Test polling, reconnects, push callbacks, and disconnect handling."""
    coordinator = LuxPowerCoordinator(
        hass,
        host=TEST_HOST,
        port=TEST_PORT,
        datalog=TEST_DATALOG,
        serial=TEST_SERIAL,
        model_id=TEST_MODEL,
        heartbeats=True,
        scan_interval=30,
    )

    # First poll when disconnected triggers connect()
    mock_client.connected = False
    data = await coordinator._async_update_data()
    mock_client.connect.assert_awaited_once()
    assert data.inputs.soc == 29

    # Push callbacks before self.data is set
    pushed_inputs = build_input_data()
    coordinator._handle_holding_push({21: 128})
    coordinator._handle_input_push(pushed_inputs)
    assert coordinator.data.inputs == pushed_inputs

    # Push callbacks after self.data is set
    coordinator._handle_holding_push({21: 256})
    assert coordinator.data.holdings.get(21) == 256
    coordinator._handle_input_push(pushed_inputs)
    assert coordinator.data.holdings.get(21) == 256

    # Disconnect callback logs without raising
    coordinator._handle_disconnect(RuntimeError("dropped"))

    await coordinator.async_shutdown()
    mock_client.disconnect.assert_awaited()


async def test_coordinator_error_translation_and_commands(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Test UpdateFailed and HomeAssistantError translations."""
    coordinator = LuxPowerCoordinator(
        hass,
        host=TEST_HOST,
        port=TEST_PORT,
        datalog=TEST_DATALOG,
        serial=TEST_SERIAL,
        model_id=TEST_MODEL,
        heartbeats=True,
        scan_interval=30,
    )
    coordinator.data = await coordinator._async_update_data()

    # Connected already on second poll -> no extra connect()
    mock_client.connect.reset_mock()
    await coordinator._async_update_data()
    mock_client.connect.assert_not_awaited()

    # Poll failure raises UpdateFailed and disconnects
    mock_client.poll_inputs.side_effect = LuxPowerCommandError("poll failed")
    with pytest.raises(UpdateFailed):
        await coordinator._async_update_data()
    mock_client.disconnect.assert_awaited()

    # Commands reconnect if disconnected and translate LuxPowerError
    mock_client.connected = False
    mock_client.connect.reset_mock()
    await coordinator.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
    mock_client.connect.assert_awaited_once()

    await coordinator.async_set_time_slot(
        TimeSlotType.AC_CHARGE, 1, TimeSlot(1, 0, 2, 0)
    )
    await coordinator.async_sync_time(datetime(2026, 12, 18, 12, 0, 0))

    mock_client.write_holding.side_effect = LuxPowerCommandError("rejected")
    with pytest.raises(HomeAssistantError):
        await coordinator.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)

    # _run_command when coordinator.data is None (fresh coordinator)
    fresh = LuxPowerCoordinator(
        hass,
        host=TEST_HOST,
        port=TEST_PORT,
        datalog=TEST_DATALOG,
        serial=TEST_SERIAL,
        model_id=TEST_MODEL,
        heartbeats=True,
        scan_interval=30,
    )
    mock_client.write_holding.side_effect = None
    await fresh.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
