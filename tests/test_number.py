"""Tests for LuxPower Inverters number platform."""

from unittest.mock import MagicMock

from pyluxpower import HoldingState, HoldRegister
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.const import DOMAIN
from custom_components.lxp_inverters.coordinator import LuxPowerData
from custom_components.lxp_inverters.number import NUMBER_DESCRIPTIONS
from homeassistant.components.number import (
    ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from tests.conftest import TEST_SERIAL


async def test_numbers_read_and_write(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test number entities read scaled values and write holding registers."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    entries = er.async_entries_for_config_entry(
        entity_registry, mock_config_entry.entry_id
    )
    num_entries = [e for e in entries if e.domain == NUMBER_DOMAIN]
    assert len(num_entries) == len(NUMBER_DESCRIPTIONS)

    # Check percentage register
    eod_id = entity_registry.async_get_entity_id(
        NUMBER_DOMAIN, DOMAIN, f"{TEST_SERIAL}_discharge_cutoff_soc"
    )
    assert eod_id is not None
    state = hass.states.get(eod_id)
    assert state is not None
    assert float(state.state) == 25.0

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: eod_id, ATTR_VALUE: 30},
        blocking=True,
    )
    mock_client.write_holding.assert_awaited_with(
        HoldRegister.DISCHG_CUT_OFF_SOC_EOD, 30
    )

    # Check voltage register with /10 scaling (400 -> 40.0 V, 48.5 V -> 485)
    start_v_id = entity_registry.async_get_entity_id(
        NUMBER_DOMAIN, DOMAIN, f"{TEST_SERIAL}_ac_charge_start_voltage"
    )
    assert start_v_id is not None
    v_state = hass.states.get(start_v_id)
    assert v_state is not None
    assert float(v_state.state) == 40.0

    await hass.services.async_call(
        NUMBER_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: start_v_id, ATTR_VALUE: 48.5},
        blocking=True,
    )
    mock_client.write_holding.assert_awaited_with(
        HoldRegister.AC_CHARGE_START_BATTERY_VOLTAGE, 485
    )

    # Missing register returns unknown
    coordinator = mock_config_entry.runtime_data
    coordinator.async_set_updated_data(
        LuxPowerData(inputs=coordinator.data.inputs, holdings=HoldingState({}))
    )
    await hass.async_block_till_done()
    assert hass.states.get(eod_id).state == STATE_UNKNOWN  # type: ignore[union-attr]
