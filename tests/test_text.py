"""Tests for LuxPower Inverters schedule time-slot text platform."""

from unittest.mock import MagicMock

from pyluxpower import HoldingState, TimeSlot, TimeSlotType
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.const import DOMAIN
from custom_components.lxp_inverters.text import TEXT_DESCRIPTIONS
from homeassistant.components.text import (
    ATTR_VALUE,
    DOMAIN as TEXT_DOMAIN,
    SERVICE_SET_VALUE,
)
from homeassistant.const import ATTR_ENTITY_ID, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er
from tests.conftest import TEST_SERIAL


async def test_text_time_slots_read_write_and_validation(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Test all 12 time slots read/write and reject invalid formats."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    entries = er.async_entries_for_config_entry(
        entity_registry, mock_config_entry.entry_id
    )
    text_entries = [e for e in entries if e.domain == TEXT_DOMAIN]
    assert len(text_entries) == len(TEXT_DESCRIPTIONS) == 12

    slot1_id = entity_registry.async_get_entity_id(
        TEXT_DOMAIN, DOMAIN, f"{TEST_SERIAL}_ac_charge_slot_1"
    )
    assert slot1_id is not None
    state = hass.states.get(slot1_id)
    assert state is not None
    assert state.state == "15:30-17:00"

    await hass.services.async_call(
        TEXT_DOMAIN,
        SERVICE_SET_VALUE,
        {ATTR_ENTITY_ID: slot1_id, ATTR_VALUE: "01:15-05:45"},
        blocking=True,
    )
    mock_client.set_time_slot.assert_awaited_with(
        TimeSlotType.AC_CHARGE, 1, TimeSlot(1, 15, 5, 45)
    )

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            TEXT_DOMAIN,
            SERVICE_SET_VALUE,
            {ATTR_ENTITY_ID: slot1_id, ATTR_VALUE: "25:00-06:00"},
            blocking=True,
        )

    # Also test entity method directly when HA regex check is bypassed
    entity_comp = hass.data["entity_components"][TEXT_DOMAIN]
    entity_obj = entity_comp.get_entity(slot1_id)
    assert entity_obj is not None
    with pytest.raises(ServiceValidationError):
        await entity_obj.async_set_value("25:00-06:00")

    # Empty holdings -> unknown
    holdings = mock_config_entry.runtime_data.holdings
    holdings.async_set_updated_data(HoldingState({}))
    await hass.async_block_till_done()
    assert hass.states.get(slot1_id).state == STATE_UNKNOWN  # type: ignore[union-attr]

    # Invalid device registers (0xFFFF) -> unknown with deduplicated warning
    caplog.clear()
    holdings.async_set_updated_data(HoldingState({68: 0xFFFF, 69: 0xFFFF}))
    await hass.async_block_till_done()
    assert hass.states.get(slot1_id).state == STATE_UNKNOWN  # type: ignore[union-attr]
    warnings = [
        rec
        for rec in caplog.records
        if rec.levelname == "WARNING" and "ac_charge_slot_1" in rec.message
    ]
    assert len(warnings) == 1

    # Re-reading the same invalid registers does not emit duplicate warnings
    assert entity_obj.native_value is None
    warnings = [
        rec
        for rec in caplog.records
        if rec.levelname == "WARNING" and "ac_charge_slot_1" in rec.message
    ]
    assert len(warnings) == 1

    # Valid registers recover cleanly
    start_reg, end_reg = TimeSlot(15, 30, 17, 0).to_registers()
    holdings.async_set_updated_data(HoldingState({68: start_reg, 69: end_reg}))
    await hass.async_block_till_done()
    assert hass.states.get(slot1_id).state == "15:30-17:00"  # type: ignore[union-attr]
