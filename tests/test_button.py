"""Tests for LuxPower Inverters button platform."""

from unittest.mock import MagicMock

from pyluxpower import LuxPowerCommandError
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.const import DOMAIN
from homeassistant.components.button import DOMAIN as BUTTON_DOMAIN, SERVICE_PRESS
from homeassistant.const import ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from tests.conftest import TEST_SERIAL


async def test_sync_time_button(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test pressing sync_time button triggers clock synchronization."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    btn_id = entity_registry.async_get_entity_id(
        BUTTON_DOMAIN, DOMAIN, f"{TEST_SERIAL}_sync_time"
    )
    assert btn_id is not None

    await hass.services.async_call(
        BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: btn_id}, blocking=True
    )
    mock_client.sync_time.assert_awaited_once()

    mock_client.sync_time.side_effect = LuxPowerCommandError("failed")
    with pytest.raises(HomeAssistantError):
        await hass.services.async_call(
            BUTTON_DOMAIN, SERVICE_PRESS, {ATTR_ENTITY_ID: btn_id}, blocking=True
        )
