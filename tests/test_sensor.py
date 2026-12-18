"""Tests for LuxPower Inverters sensor platform and capability filtering."""

from unittest.mock import MagicMock, patch

from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.const import CONF_MODEL, DOMAIN
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from tests.conftest import TEST_CONFIG_DATA, TEST_SERIAL, make_mock_client


async def test_sensors_lxp6k_hybrid_capability_filtering(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Test LXP 6K Hybrid excludes PV3, 3-phase, split-phase EPS, and generator."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    entries = er.async_entries_for_config_entry(
        entity_registry, mock_config_entry.entry_id
    )
    sensor_uids = {e.unique_id for e in entries if e.domain == "sensor"}

    assert f"{TEST_SERIAL}_pv_power" in sensor_uids
    assert f"{TEST_SERIAL}_pv1_power" in sensor_uids
    assert f"{TEST_SERIAL}_pv2_power" in sensor_uids
    assert f"{TEST_SERIAL}_grid_import_power" in sensor_uids
    assert f"{TEST_SERIAL}_eps_voltage" in sensor_uids

    # Excluded for single-phase 2-string LXP 6K Hybrid
    assert f"{TEST_SERIAL}_pv3_power" not in sensor_uids
    assert f"{TEST_SERIAL}_grid_voltage_l2" not in sensor_uids
    assert f"{TEST_SERIAL}_eps_l1_voltage" not in sensor_uids
    assert f"{TEST_SERIAL}_generator_power" not in sensor_uids

    # Verify representative state values
    pv_state = hass.states.get("sensor.lxp_6k_hybrid_2102013208_pv_power")
    assert pv_state is not None
    assert pv_state.state == "276"

    soc_state = hass.states.get(
        "sensor.lxp_6k_hybrid_2102013208_battery_state_of_charge"
    )
    assert soc_state is not None
    assert soc_state.state == "29"

    status_state = hass.states.get("sensor.lxp_6k_hybrid_2102013208_inverter_status")
    assert status_state is not None
    assert status_state.state == "PV Charge On-grid"

    # Enable disabled-by-default diagnostic sensor and reload to verify value_fn
    bus1_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{TEST_SERIAL}_bus_1_voltage"
    )
    assert bus1_entity_id is not None
    entity_registry.async_update_entity(bus1_entity_id, disabled_by=None)
    await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    bus1_state = hass.states.get(bus1_entity_id)
    assert bus1_state is not None
    assert bus1_state.state == "369.9"


async def test_sensors_generic_model_all_entities(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
) -> None:
    """Test Generic LuxPower enables PV3, 3-phase, split-phase EPS, and generator."""
    generic_client = make_mock_client(model_id="generic", include_bank4=True)
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=f"Generic LuxPower ({TEST_SERIAL})",
        data={**TEST_CONFIG_DATA, CONF_MODEL: "generic"},
        unique_id=TEST_SERIAL,
    )
    entry.add_to_hass(hass)

    with (
        patch(
            "custom_components.lxp_inverters.coordinator.LuxPowerClient",
            return_value=generic_client,
        ),
        patch(
            "custom_components.lxp_inverters.config_flow.LuxPowerClient",
            return_value=generic_client,
        ),
    ):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    entries = er.async_entries_for_config_entry(entity_registry, entry.entry_id)
    sensor_uids = {e.unique_id for e in entries if e.domain == "sensor"}

    for expected_key in (
        "pv3_power",
        "pv3_voltage",
        "pv3_energy_today",
        "pv3_energy_total",
        "grid_voltage_l2",
        "grid_voltage_l3",
        "eps_voltage_l2",
        "eps_voltage_l3",
        "eps_l1_voltage",
        "eps_l2_voltage",
        "eps_l1_active_power",
        "eps_l2_active_power",
        "eps_l1_apparent_power",
        "eps_l2_apparent_power",
        "eps_l1_energy_today",
        "eps_l2_energy_today",
        "eps_l1_energy_total",
        "eps_l2_energy_total",
        "generator_voltage",
        "generator_frequency",
        "generator_power",
        "generator_energy_today",
        "generator_energy_total",
    ):
        assert f"{TEST_SERIAL}_{expected_key}" in sensor_uids

    gen_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{TEST_SERIAL}_generator_power"
    )
    assert gen_entity_id is not None
    gen_state = hass.states.get(gen_entity_id)
    assert gen_state is not None
    assert gen_state.state == "500"
