"""Tests for LuxPower Inverters integration setup and unload."""

from unittest.mock import MagicMock

from pyluxpower import LuxPowerCommandError, LuxPowerConnectionError
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.const import CONF_HEARTBEATS
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant


async def test_setup_unload_and_options_reload(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test setting up, reloading on options update, and unloading."""
    mock_config_entry.add_to_hass(hass)

    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_config_entry.runtime_data is not None
    assert mock_config_entry.update_listeners == []

    # Updating options via OptionsFlowWithReload reloads the entry automatically
    opt_result = await hass.config_entries.options.async_init(
        mock_config_entry.entry_id
    )
    await hass.config_entries.options.async_configure(
        opt_result["flow_id"],
        user_input={CONF_HEARTBEATS: False, "scan_interval": 15},
    )
    await hass.async_block_till_done()
    assert mock_config_entry.state is ConfigEntryState.LOADED
    assert mock_client.init_kwargs["heartbeats"] is False

    assert await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()
    reloaded = hass.config_entries.async_get_entry(mock_config_entry.entry_id)
    assert reloaded is not None
    assert reloaded.state is ConfigEntryState.NOT_LOADED
    mock_client.disconnect.assert_awaited()


async def test_setup_entry_connection_failure(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test ConfigEntryNotReady when initial refresh fails."""
    mock_client.poll_inputs.side_effect = LuxPowerConnectionError("unreachable")
    mock_config_entry.add_to_hass(hass)

    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_setup_entry_holdings_failure_cleans_up_hub(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test failed holdings first refresh shuts down the hub and disconnects."""
    mock_client.read_all_holdings.side_effect = LuxPowerCommandError("holdings failed")
    mock_config_entry.add_to_hass(hass)

    await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    assert mock_config_entry.state is ConfigEntryState.SETUP_RETRY
    mock_client.disconnect.assert_awaited_once()
