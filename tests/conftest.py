"""Shared test fixtures for LuxPower Inverters."""

from collections.abc import Generator
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

from pyluxpower import (
    TIME_SLOT_REGISTERS,
    HoldingState,
    HoldRegister,
    InputData,
    TimeSlot,
    get_inverter_model,
)
import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lxp_inverters.const import (
    CONF_DATALOG,
    CONF_HEARTBEATS,
    CONF_MODEL,
    CONF_SERIAL,
    DOMAIN,
)

TEST_HOST = "192.168.80.13"
TEST_PORT = 8000
TEST_DATALOG = "BA12090474"
TEST_SERIAL = "2102013208"
TEST_MODEL = "lxp_6k_hybrid"

TEST_CONFIG_DATA: dict[str, Any] = {
    "host": TEST_HOST,
    "port": TEST_PORT,
    CONF_DATALOG: TEST_DATALOG,
    CONF_SERIAL: TEST_SERIAL,
    CONF_MODEL: TEST_MODEL,
    CONF_HEARTBEATS: True,
    "scan_interval": 30,
}


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Enable loading custom components in Home Assistant test harness."""


def build_input_data(*, include_bank4: bool = False) -> InputData:
    """Return a realistic InputData snapshot."""
    return InputData(
        status=12,
        v_pv_1=301.5,
        v_pv_2=312.8,
        v_pv_3=0.0,
        v_bat=48.9,
        soc=29,
        soh=99,
        internal_fault=0,
        p_pv=276,
        p_pv_1=129,
        p_pv_2=147,
        p_pv_3=0,
        p_battery=54,
        p_charge=54,
        p_discharge=0,
        v_ac_r=230.9,
        v_ac_s=231.0 if include_bank4 else 0.0,
        v_ac_t=232.0 if include_bank4 else 0.0,
        f_ac=50.01,
        p_inv=200,
        p_rec=0,
        pf=1.0,
        v_eps_r=230.9,
        v_eps_s=231.0 if include_bank4 else 0.0,
        v_eps_t=232.0 if include_bank4 else 0.0,
        f_eps=50.01,
        p_eps=0,
        s_eps=0,
        p_grid=1717,
        p_to_grid=0,
        p_to_user=1717,
        e_pv_day=1.3,
        e_pv_day_1=0.6,
        e_pv_day_2=0.7,
        e_pv_day_3=0.0,
        e_inv_day=0.9,
        e_rec_day=0.0,
        e_chg_day=0.2,
        e_dischg_day=0.0,
        e_eps_day=0.0,
        e_to_grid_day=0.0,
        e_to_user_day=35.9,
        v_bus_1=369.9,
        v_bus_2=296.3,
        e_pv_all=28191.0,
        e_pv_all_1=14039.3,
        e_pv_all_2=14151.7,
        e_pv_all_3=0.0,
        e_inv_all=25386.0,
        e_rec_all=34.3,
        e_chg_all=7249.7,
        e_dischg_all=6496.4,
        e_eps_all=6.0,
        e_to_grid_all=10395.1,
        e_to_user_all=10757.4,
        fault_code=0,
        warning_code=0,
        t_inner=40,
        t_rad_1=25,
        t_rad_2=25,
        t_bat=22,
        runtime=111438970,
        max_chg_curr=150.0,
        max_dischg_curr=150.0,
        charge_volt_ref=53.2,
        dischg_cut_volt=40.0,
        bat_status_0=0,
        bat_status_1=0,
        bat_status_2=0,
        bat_status_3=0,
        bat_status_4=0,
        bat_status_5=192,
        bat_status_6=0,
        bat_status_7=0,
        bat_status_8=0,
        bat_status_9=0,
        bat_status_inv=3,
        bat_count=6,
        bat_capacity=300,
        bat_current=1.1,
        bms_event_1=0,
        bms_event_2=0,
        max_cell_voltage=3.31,
        min_cell_voltage=3.29,
        max_cell_temp=24.5,
        min_cell_temp=23.0,
        bms_fw_update_state=0,
        cycle_count=42,
        vbat_inv=49.2,
        v_gen=230.0 if include_bank4 else None,
        f_gen=50.0 if include_bank4 else None,
        p_gen=500 if include_bank4 else None,
        e_gen_day=1.0 if include_bank4 else None,
        e_gen_all=10.0 if include_bank4 else None,
        v_eps_l1=120.0 if include_bank4 else None,
        v_eps_l2=120.0 if include_bank4 else None,
        p_eps_l1=100 if include_bank4 else None,
        p_eps_l2=150 if include_bank4 else None,
        s_eps_l1=110 if include_bank4 else None,
        s_eps_l2=160 if include_bank4 else None,
        e_eps_l1_day=0.5 if include_bank4 else None,
        e_eps_l2_day=0.6 if include_bank4 else None,
        e_eps_l1_all=5.0 if include_bank4 else None,
        e_eps_l2_all=6.0 if include_bank4 else None,
    )


def build_holding_state() -> HoldingState:
    """Return a populated HoldingState covering flags, numbers, and time slots."""
    registers: dict[int, int] = {
        int(HoldRegister.FUNC_ENABLE_1): (1 << 0) | (1 << 15),
        int(HoldRegister.FUNC_ENABLE_2): 0,
        int(HoldRegister.CHARGE_POWER_PERCENT_CMD): 100,
        int(HoldRegister.DISCHG_POWER_PERCENT_CMD): 80,
        int(HoldRegister.AC_CHARGE_POWER_CMD): 100,
        int(HoldRegister.AC_CHARGE_SOC_LIMIT): 100,
        int(HoldRegister.CHARGE_PRIORITY_POWER_CMD): 100,
        int(HoldRegister.CHARGE_PRIORITY_SOC_LIMIT): 100,
        int(HoldRegister.FORCED_DISCHG_POWER_CMD): 100,
        int(HoldRegister.FORCED_DISCHG_SOC_LIMIT): 20,
        int(HoldRegister.FEED_IN_GRID_POWER_PERCENT): 100,
        int(HoldRegister.DISCHG_CUT_OFF_SOC_EOD): 25,
        int(HoldRegister.EPS_DISCHG_CUTOFF_SOC_EOD): 10,
        int(HoldRegister.AC_CHARGE_START_BATTERY_VOLTAGE): 400,
        int(HoldRegister.AC_CHARGE_END_BATTERY_VOLTAGE): 525,
        int(HoldRegister.AC_CHARGE_START_SOC_LIMIT): 5,
        int(HoldRegister.AC_CHARGE_END_SOC_LIMIT): 100,
    }
    slot_start, slot_end = TimeSlot(15, 30, 17, 0).to_registers()
    for base_reg in TIME_SLOT_REGISTERS.values():
        registers[base_reg] = slot_start
        registers[base_reg + 1] = slot_end
    return HoldingState(registers)


def make_mock_client(
    *,
    model_id: str = TEST_MODEL,
    include_bank4: bool = False,
) -> MagicMock:
    """Build a mocked LuxPowerClient preserving callback references."""
    inputs = build_input_data(include_bank4=include_bank4)
    holdings = build_holding_state()

    client = MagicMock()
    client.connected = True
    client.model = get_inverter_model(model_id)
    client.inputs = inputs
    client.holdings = holdings
    client.unsupported_holding_banks = frozenset()

    async def _connect() -> None:
        client.connected = True

    async def _disconnect() -> None:
        client.connected = False

    client.connect = AsyncMock(side_effect=_connect)
    client.disconnect = AsyncMock(side_effect=_disconnect)
    client.poll_inputs = AsyncMock(return_value=inputs)
    client.read_all_holdings = AsyncMock(return_value=holdings)
    client.set_ac_charge = AsyncMock(return_value=128)
    client.set_charge_priority = AsyncMock(return_value=2048)
    client.set_forced_discharge = AsyncMock(return_value=1024)
    client.set_eps = AsyncMock(return_value=1)
    client.set_feed_in_grid = AsyncMock(return_value=32768)
    client.set_fast_zero_export = AsyncMock(return_value=2)
    client.write_holding = AsyncMock(return_value=50)
    client.set_time_slot = AsyncMock(return_value=TimeSlot(1, 0, 2, 0))
    client.sync_time = AsyncMock(return_value=True)
    return client


@pytest.fixture
def mock_client() -> Generator[MagicMock]:
    """Patch LuxPowerClient in both coordinator and config_flow."""
    client = make_mock_client()

    def _factory(*args: Any, **kwargs: Any) -> MagicMock:
        client.init_kwargs = kwargs
        return client

    with (
        patch(
            "custom_components.lxp_inverters.coordinator.LuxPowerClient",
            side_effect=_factory,
        ),
        patch(
            "custom_components.lxp_inverters.config_flow.LuxPowerClient",
            side_effect=_factory,
        ),
    ):
        yield client


@pytest.fixture
def mock_config_entry() -> MockConfigEntry:
    """Return a MockConfigEntry for LXP 6K Hybrid."""
    return MockConfigEntry(
        domain=DOMAIN,
        title=f"LXP 6K Hybrid ({TEST_SERIAL})",
        data=dict(TEST_CONFIG_DATA),
        unique_id=TEST_SERIAL,
    )
