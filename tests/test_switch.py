"""Tests for LuxPower Inverters switch platform."""

from unittest.mock import MagicMock

from pyluxpower import HoldingState
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.const import DOMAIN
from custom_components.lxp_inverters.coordinator import LuxPowerData
from custom_components.lxp_inverters.switch import SWITCH_DESCRIPTIONS
from homeassistant.components.switch import DOMAIN as SWITCH_DOMAIN
from homeassistant.const import (
    ATTR_ENTITY_ID,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    STATE_OFF,
    STATE_ON,
    STATE_UNKNOWN,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from tests.conftest import TEST_SERIAL


async def test_switches_turn_on_off_and_states(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test all 6 switches read states and invoke client setters."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    setter_calls = {
        "ac_charge": mock_client.set_ac_charge,
        "charge_priority": mock_client.set_charge_priority,
        "forced_discharge": mock_client.set_forced_discharge,
        "eps_mode": mock_client.set_eps,
        "feed_in_grid": mock_client.set_feed_in_grid,
        "fast_zero_export": mock_client.set_fast_zero_export,
    }

    for desc in SWITCH_DESCRIPTIONS:
        entity_id = entity_registry.async_get_entity_id(
            SWITCH_DOMAIN, DOMAIN, f"{TEST_SERIAL}_{desc.key}"
        )
        assert entity_id is not None

        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_ON, {ATTR_ENTITY_ID: entity_id}, blocking=True
        )
        setter_calls[desc.key].assert_awaited_with(True)

        await hass.services.async_call(
            SWITCH_DOMAIN, SERVICE_TURN_OFF, {ATTR_ENTITY_ID: entity_id}, blocking=True
        )
        setter_calls[desc.key].assert_awaited_with(False)

    eps_id = entity_registry.async_get_entity_id(
        SWITCH_DOMAIN, DOMAIN, f"{TEST_SERIAL}_eps_mode"
    )
    ac_id = entity_registry.async_get_entity_id(
        SWITCH_DOMAIN, DOMAIN, f"{TEST_SERIAL}_ac_charge"
    )
    assert eps_id is not None and ac_id is not None
    assert hass.states.get(eps_id).state == STATE_ON  # type: ignore[union-attr]
    assert hass.states.get(ac_id).state == STATE_OFF  # type: ignore[union-attr]

    # Empty holdings -> unknown
    coordinator = mock_config_entry.runtime_data
    coordinator.async_set_updated_data(
        LuxPowerData(inputs=coordinator.data.inputs, holdings=HoldingState({}))
    )
    await hass.async_block_till_done()
    assert hass.states.get(eps_id).state == STATE_UNKNOWN  # type: ignore[union-attr]
