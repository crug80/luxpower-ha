"""Tests for LuxPower Inverters diagnostic binary sensor platform."""

from unittest.mock import MagicMock

from pyluxpower import HoldingState, HoldRegister
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.binary_sensor import (
    BINARY_SENSOR_DESCRIPTIONS,
)
from custom_components.lxp_inverters.const import DOMAIN
from custom_components.lxp_inverters.coordinator import LuxPowerData
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from tests.conftest import TEST_SERIAL


async def test_binary_sensors_disabled_by_default_and_values(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test all diagnostic binary sensors decode flags and handle missing registers."""
    # Set register 21 bits + register 110 bits so all flags have deterministic states
    mock_client.read_all_holdings.return_value = HoldingState(
        {
            int(HoldRegister.FUNC_ENABLE_1): 0xFFFF,
            int(HoldRegister.FUNC_ENABLE_2): 0b101,
        }
    )
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    entries = er.async_entries_for_config_entry(
        entity_registry, mock_config_entry.entry_id
    )
    bin_entries = [e for e in entries if e.domain == "binary_sensor"]
    assert len(bin_entries) == len(BINARY_SENSOR_DESCRIPTIONS)

    # All disabled by default
    for entry in bin_entries:
        assert entry.disabled_by == er.RegistryEntryDisabler.INTEGRATION
        entity_registry.async_update_entity(entry.entity_id, disabled_by=None)

    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    for desc in BINARY_SENSOR_DESCRIPTIONS:
        entity_id = entity_registry.async_get_entity_id(
            "binary_sensor", DOMAIN, f"{TEST_SERIAL}_{desc.key}"
        )
        assert entity_id is not None
        state = hass.states.get(entity_id)
        assert state is not None
        assert state.state == STATE_ON

    # When holding registers are empty, binary sensors return None (unknown)
    coordinator = mock_config_entry.runtime_data
    coordinator.async_set_updated_data(
        LuxPowerData(inputs=coordinator.data.inputs, holdings=HoldingState({}))
    )
    await hass.async_block_till_done()

    first_id = entity_registry.async_get_entity_id(
        "binary_sensor", DOMAIN, f"{TEST_SERIAL}_ovf_load_derate"
    )
    assert first_id is not None
    state = hass.states.get(first_id)
    assert state is not None
    assert state.state == STATE_UNKNOWN

    # Also test OFF state
    coordinator.async_set_updated_data(
        LuxPowerData(
            inputs=coordinator.data.inputs,
            holdings=HoldingState(
                {
                    int(HoldRegister.FUNC_ENABLE_1): 0,
                    int(HoldRegister.FUNC_ENABLE_2): 0,
                }
            ),
        )
    )
    await hass.async_block_till_done()
    state = hass.states.get(first_id)
    assert state is not None
    assert state.state == STATE_OFF
