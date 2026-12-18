"""Tests for LuxPower Inverters diagnostics."""

from unittest.mock import MagicMock

from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.const import CONF_DATALOG, CONF_SERIAL
from custom_components.lxp_inverters.diagnostics import (
    async_get_config_entry_diagnostics,
)
from homeassistant.components.diagnostics import REDACTED
from homeassistant.const import CONF_HOST
from homeassistant.core import HomeAssistant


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

    assert diag["model"]["model_id"] == "lxp_6k_hybrid"
    assert diag["data"]["inputs"]["soc"] == 29
    assert "21" in diag["data"]["holding_registers"]
