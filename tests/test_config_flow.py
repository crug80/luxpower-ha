"""Tests for LuxPower Inverters config, reconfigure, and options flows."""

from datetime import timedelta
from unittest.mock import MagicMock, patch

from pyluxpower import (
    LuxPowerConnectionError,
    LuxPowerError,
    LuxPowerTimeoutError,
)
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.const import (
    CONF_DATALOG,
    CONF_HEARTBEATS,
    CONF_SERIAL,
    DOMAIN,
)
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from tests.conftest import TEST_CONFIG_DATA, TEST_HOST, TEST_SERIAL

CONNECTION_DATA = {
    k: v
    for k, v in TEST_CONFIG_DATA.items()
    if k not in {CONF_HEARTBEATS, CONF_SCAN_INTERVAL}
}


async def test_user_flow_success(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Test successful user config flow."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "user"

    with patch("custom_components.lxp_inverters.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"], user_input=dict(TEST_CONFIG_DATA)
        )

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == f"LXP 6K Hybrid ({TEST_SERIAL})"
    assert result["data"] == CONNECTION_DATA
    assert result["options"] == {CONF_HEARTBEATS: True, CONF_SCAN_INTERVAL: 30}
    mock_client.connect.assert_awaited_once()
    mock_client.poll_inputs.assert_awaited_once()
    mock_client.disconnect.assert_awaited_once()


async def test_user_flow_validation_and_connection_errors(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Test form validation and connection error mapping."""
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )

    # Invalid datalog
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={**TEST_CONFIG_DATA, CONF_DATALOG: "SHORT"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {CONF_DATALOG: "invalid_datalog"}

    # Invalid serial
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={**TEST_CONFIG_DATA, CONF_SERIAL: "SHORT"},
    )
    assert result["errors"] == {CONF_SERIAL: "invalid_serial"}

    # Timeout
    mock_client.poll_inputs.side_effect = LuxPowerTimeoutError("timed out")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=dict(TEST_CONFIG_DATA)
    )
    assert result["errors"] == {"base": "timeout"}

    # Cannot connect
    mock_client.poll_inputs.side_effect = LuxPowerConnectionError("refused")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=dict(TEST_CONFIG_DATA)
    )
    assert result["errors"] == {"base": "cannot_connect"}

    # Generic LuxPowerError
    mock_client.poll_inputs.side_effect = LuxPowerError("protocol error")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=dict(TEST_CONFIG_DATA)
    )
    assert result["errors"] == {"base": "cannot_connect"}

    # Unexpected exception
    mock_client.poll_inputs.side_effect = RuntimeError("boom")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=dict(TEST_CONFIG_DATA)
    )
    assert result["errors"] == {"base": "unknown"}


async def test_user_flow_duplicate_abort(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test aborting when inverter serial is already configured."""
    mock_config_entry.add_to_hass(hass)

    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], user_input=dict(TEST_CONFIG_DATA)
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_flow(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test reconfigure flow updates host without losing entry."""
    mock_config_entry.add_to_hass(hass)

    result = await mock_config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "reconfigure"
    schema_keys = {key.schema for key in result["data_schema"].schema}
    assert schema_keys == {CONF_HOST, CONF_PORT, CONF_DATALOG, CONF_SERIAL, "model"}
    suggested = {
        key.schema: key.description["suggested_value"]
        for key in result["data_schema"].schema
        if key.description and "suggested_value" in key.description
    }
    assert suggested[CONF_HOST] == TEST_HOST

    # Error path first
    mock_client.connect.side_effect = LuxPowerConnectionError("down")
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={**CONNECTION_DATA, "host": "192.168.80.99"},
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_connect"}

    # Success path
    mock_client.connect.side_effect = None
    with patch("custom_components.lxp_inverters.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(
            result["flow_id"],
            user_input={**CONNECTION_DATA, "host": "192.168.80.99"},
        )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert mock_config_entry.data["host"] == "192.168.80.99"


async def test_reconfigure_flow_wrong_device_abort(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test reconfigure aborts with wrong_device when inverter serial changes."""
    mock_config_entry.add_to_hass(hass)

    result = await mock_config_entry.start_reconfigure_flow(hass)
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        user_input={**CONNECTION_DATA, CONF_SERIAL: "9999999999"},
    )

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "wrong_device"
    assert mock_config_entry.data[CONF_SERIAL] == TEST_SERIAL


async def test_reconfigure_preserves_options_flow_settings(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Reconfigure keeps runtime options untouched and validates with active values."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    # Update runtime options via Options Flow
    opt_result = await hass.config_entries.options.async_init(
        mock_config_entry.entry_id
    )
    opt_result = await hass.config_entries.options.async_configure(
        opt_result["flow_id"],
        user_input={CONF_HEARTBEATS: False, CONF_SCAN_INTERVAL: 10},
    )
    await hass.async_block_till_done()
    assert opt_result["type"] is FlowResultType.CREATE_ENTRY
    assert mock_config_entry.options == {
        CONF_HEARTBEATS: False,
        CONF_SCAN_INTERVAL: 10,
    }

    # Reconfigure connection host only; options must stay intact
    rec_result = await mock_config_entry.start_reconfigure_flow(hass)
    rec_result = await hass.config_entries.flow.async_configure(
        rec_result["flow_id"],
        user_input={**CONNECTION_DATA, CONF_HOST: "192.168.80.99"},
    )
    await hass.async_block_till_done()

    assert rec_result["type"] is FlowResultType.ABORT
    assert rec_result["reason"] == "reconfigure_successful"
    assert "has an update listener" not in caplog.text
    assert mock_config_entry.data[CONF_HOST] == "192.168.80.99"
    assert mock_config_entry.options == {
        CONF_HEARTBEATS: False,
        CONF_SCAN_INTERVAL: 10,
    }
    assert mock_client.init_kwargs["heartbeats"] is False
    assert mock_config_entry.runtime_data.telemetry.update_interval == timedelta(
        seconds=10
    )

    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()


async def test_options_flow(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test options flow updates heartbeats and scan_interval."""
    mock_config_entry.add_to_hass(hass)

    with patch("custom_components.lxp_inverters.async_setup_entry", return_value=True):
        await hass.config_entries.async_setup(mock_config_entry.entry_id)

    result = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "init"

    result = await hass.config_entries.options.async_configure(
        result["flow_id"],
        user_input={CONF_HEARTBEATS: False, "scan_interval": 10},
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_HEARTBEATS: False, "scan_interval": 10}

    # Re-opening options exposes saved values via suggested_value
    reopened = await hass.config_entries.options.async_init(mock_config_entry.entry_id)
    assert reopened["type"] is FlowResultType.FORM
    assert reopened["data_schema"] is not None
    suggested = {
        key.schema: key.description["suggested_value"]
        for key in reopened["data_schema"].schema
        if key.description and "suggested_value" in key.description
    }
    assert suggested == {CONF_HEARTBEATS: False, CONF_SCAN_INTERVAL: 10}
