"""Sensor platform for LuxPower Inverters."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from pyluxpower import InputData, InverterCapabilities

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfApparentPower,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfEnergy,
    UnitOfFrequency,
    UnitOfPower,
    UnitOfTemperature,
    UnitOfTime,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType

from . import LuxPowerConfigEntry
from .coordinator import LuxPowerTelemetryCoordinator
from .entity import LuxPowerEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class LuxPowerSensorEntityDescription(SensorEntityDescription):
    """Describe a LuxPower sensor entity."""

    value_fn: Callable[[InputData], StateType]
    supported_fn: Callable[[InverterCapabilities], bool] = lambda _: True


def _pv3(caps: InverterCapabilities) -> bool:
    return caps.pv_strings >= 3


def _three_phase(caps: InverterCapabilities) -> bool:
    return caps.phases >= 3


def _eps(caps: InverterCapabilities) -> bool:
    return caps.has_eps


def _split_phase_eps(caps: InverterCapabilities) -> bool:
    return caps.has_split_phase_eps


def _generator(caps: InverterCapabilities) -> bool:
    return caps.has_generator


SENSOR_DESCRIPTIONS: tuple[LuxPowerSensorEntityDescription, ...] = (
    # Status & diagnostics
    LuxPowerSensorEntityDescription(
        key="inverter_status",
        translation_key="inverter_status",
        value_fn=lambda d: d.status_text,
    ),
    LuxPowerSensorEntityDescription(
        key="fault_code",
        translation_key="fault_code",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.fault_text,
    ),
    LuxPowerSensorEntityDescription(
        key="warning_code",
        translation_key="warning_code",
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.warning_text,
    ),
    LuxPowerSensorEntityDescription(
        key="total_runtime",
        translation_key="total_runtime",
        device_class=SensorDeviceClass.DURATION,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfTime.SECONDS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.runtime,
    ),
    LuxPowerSensorEntityDescription(
        key="inverter_temperature",
        translation_key="inverter_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.t_inner,
    ),
    LuxPowerSensorEntityDescription(
        key="radiator_1_temperature",
        translation_key="radiator_1_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.t_rad_1,
    ),
    LuxPowerSensorEntityDescription(
        key="radiator_2_temperature",
        translation_key="radiator_2_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.t_rad_2,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_temperature",
        translation_key="battery_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        value_fn=lambda d: d.t_bat,
    ),
    # PV
    LuxPowerSensorEntityDescription(
        key="pv_power",
        translation_key="pv_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_pv,
    ),
    LuxPowerSensorEntityDescription(
        key="pv1_power",
        translation_key="pv1_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_pv_1,
    ),
    LuxPowerSensorEntityDescription(
        key="pv2_power",
        translation_key="pv2_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_pv_2,
    ),
    LuxPowerSensorEntityDescription(
        key="pv3_power",
        translation_key="pv3_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_pv_3,
        supported_fn=_pv3,
    ),
    LuxPowerSensorEntityDescription(
        key="pv1_voltage",
        translation_key="pv1_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_pv_1,
    ),
    LuxPowerSensorEntityDescription(
        key="pv2_voltage",
        translation_key="pv2_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_pv_2,
    ),
    LuxPowerSensorEntityDescription(
        key="pv3_voltage",
        translation_key="pv3_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_pv_3,
        supported_fn=_pv3,
    ),
    LuxPowerSensorEntityDescription(
        key="pv_energy_today",
        translation_key="pv_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_pv_day,
    ),
    LuxPowerSensorEntityDescription(
        key="pv1_energy_today",
        translation_key="pv1_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_pv_day_1,
    ),
    LuxPowerSensorEntityDescription(
        key="pv2_energy_today",
        translation_key="pv2_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_pv_day_2,
    ),
    LuxPowerSensorEntityDescription(
        key="pv3_energy_today",
        translation_key="pv3_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_pv_day_3,
        supported_fn=_pv3,
    ),
    LuxPowerSensorEntityDescription(
        key="pv_energy_total",
        translation_key="pv_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_pv_all,
    ),
    LuxPowerSensorEntityDescription(
        key="pv1_energy_total",
        translation_key="pv1_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_pv_all_1,
    ),
    LuxPowerSensorEntityDescription(
        key="pv2_energy_total",
        translation_key="pv2_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_pv_all_2,
    ),
    LuxPowerSensorEntityDescription(
        key="pv3_energy_total",
        translation_key="pv3_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_pv_all_3,
        supported_fn=_pv3,
    ),
    # Battery & BMS
    LuxPowerSensorEntityDescription(
        key="battery_soc",
        translation_key="battery_soc",
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        value_fn=lambda d: d.soc,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_soh",
        translation_key="battery_soh",
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=PERCENTAGE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.soh,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_voltage",
        translation_key="battery_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_bat,
    ),
    LuxPowerSensorEntityDescription(
        key="inverter_battery_voltage",
        translation_key="inverter_battery_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.vbat_inv,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_net_power",
        translation_key="battery_net_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_battery,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_charge_power",
        translation_key="battery_charge_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_charge,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_discharge_power",
        translation_key="battery_discharge_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_discharge,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_charge_energy_today",
        translation_key="battery_charge_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_chg_day,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_discharge_energy_today",
        translation_key="battery_discharge_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_dischg_day,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_charge_energy_total",
        translation_key="battery_charge_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_chg_all,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_discharge_energy_total",
        translation_key="battery_discharge_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_dischg_all,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_current",
        translation_key="battery_current",
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        value_fn=lambda d: d.bat_current,
    ),
    LuxPowerSensorEntityDescription(
        key="bms_max_charge_current",
        translation_key="bms_max_charge_current",
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.max_chg_curr,
    ),
    LuxPowerSensorEntityDescription(
        key="bms_max_discharge_current",
        translation_key="bms_max_discharge_current",
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.max_dischg_curr,
    ),
    LuxPowerSensorEntityDescription(
        key="bms_charge_voltage_ref",
        translation_key="bms_charge_voltage_ref",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.charge_volt_ref,
    ),
    LuxPowerSensorEntityDescription(
        key="bms_discharge_cutoff_voltage",
        translation_key="bms_discharge_cutoff_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.dischg_cut_volt,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_modules",
        translation_key="battery_modules",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.bat_count,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_capacity",
        translation_key="battery_capacity",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.bat_capacity,
    ),
    LuxPowerSensorEntityDescription(
        key="battery_cycles",
        translation_key="battery_cycles",
        state_class=SensorStateClass.TOTAL_INCREASING,
        entity_category=EntityCategory.DIAGNOSTIC,
        value_fn=lambda d: d.cycle_count,
    ),
    LuxPowerSensorEntityDescription(
        key="bms_min_cell_voltage",
        translation_key="bms_min_cell_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.min_cell_voltage,
    ),
    LuxPowerSensorEntityDescription(
        key="bms_max_cell_voltage",
        translation_key="bms_max_cell_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.max_cell_voltage,
    ),
    LuxPowerSensorEntityDescription(
        key="bms_min_cell_temperature",
        translation_key="bms_min_cell_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.min_cell_temp,
    ),
    LuxPowerSensorEntityDescription(
        key="bms_max_cell_temperature",
        translation_key="bms_max_cell_temperature",
        device_class=SensorDeviceClass.TEMPERATURE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfTemperature.CELSIUS,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.max_cell_temp,
    ),
    # Grid & Inverter
    LuxPowerSensorEntityDescription(
        key="grid_voltage",
        translation_key="grid_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_ac_r,
    ),
    LuxPowerSensorEntityDescription(
        key="grid_voltage_l2",
        translation_key="grid_voltage_l2",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_ac_s,
        supported_fn=_three_phase,
    ),
    LuxPowerSensorEntityDescription(
        key="grid_voltage_l3",
        translation_key="grid_voltage_l3",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_ac_t,
        supported_fn=_three_phase,
    ),
    LuxPowerSensorEntityDescription(
        key="grid_frequency",
        translation_key="grid_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        value_fn=lambda d: d.f_ac,
    ),
    LuxPowerSensorEntityDescription(
        key="power_factor",
        translation_key="power_factor",
        device_class=SensorDeviceClass.POWER_FACTOR,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d.pf,
    ),
    LuxPowerSensorEntityDescription(
        key="bus_1_voltage",
        translation_key="bus_1_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.v_bus_1,
    ),
    LuxPowerSensorEntityDescription(
        key="bus_2_voltage",
        translation_key="bus_2_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda d: d.v_bus_2,
    ),
    LuxPowerSensorEntityDescription(
        key="grid_net_power",
        translation_key="grid_net_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_grid,
    ),
    LuxPowerSensorEntityDescription(
        key="grid_import_power",
        translation_key="grid_import_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_to_user,
    ),
    LuxPowerSensorEntityDescription(
        key="grid_export_power",
        translation_key="grid_export_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_to_grid,
    ),
    LuxPowerSensorEntityDescription(
        key="grid_import_energy_today",
        translation_key="grid_import_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_to_user_day,
    ),
    LuxPowerSensorEntityDescription(
        key="grid_export_energy_today",
        translation_key="grid_export_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_to_grid_day,
    ),
    LuxPowerSensorEntityDescription(
        key="grid_import_energy_total",
        translation_key="grid_import_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_to_user_all,
    ),
    LuxPowerSensorEntityDescription(
        key="grid_export_energy_total",
        translation_key="grid_export_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_to_grid_all,
    ),
    LuxPowerSensorEntityDescription(
        key="inverter_power",
        translation_key="inverter_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_inv,
    ),
    LuxPowerSensorEntityDescription(
        key="ac_charge_power",
        translation_key="ac_charge_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_rec,
    ),
    LuxPowerSensorEntityDescription(
        key="inverter_energy_today",
        translation_key="inverter_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_inv_day,
    ),
    LuxPowerSensorEntityDescription(
        key="ac_charge_energy_today",
        translation_key="ac_charge_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_rec_day,
    ),
    LuxPowerSensorEntityDescription(
        key="inverter_energy_total",
        translation_key="inverter_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_inv_all,
    ),
    LuxPowerSensorEntityDescription(
        key="ac_charge_energy_total",
        translation_key="ac_charge_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_rec_all,
    ),
    # EPS
    LuxPowerSensorEntityDescription(
        key="eps_voltage",
        translation_key="eps_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_eps_r,
        supported_fn=_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_voltage_l2",
        translation_key="eps_voltage_l2",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_eps_s,
        supported_fn=_three_phase,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_voltage_l3",
        translation_key="eps_voltage_l3",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_eps_t,
        supported_fn=_three_phase,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_frequency",
        translation_key="eps_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        value_fn=lambda d: d.f_eps,
        supported_fn=_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_active_power",
        translation_key="eps_active_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_eps,
        supported_fn=_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_apparent_power",
        translation_key="eps_apparent_power",
        device_class=SensorDeviceClass.APPARENT_POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
        value_fn=lambda d: d.s_eps,
        supported_fn=_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_energy_today",
        translation_key="eps_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_eps_day,
        supported_fn=_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_energy_total",
        translation_key="eps_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_eps_all,
        supported_fn=_eps,
    ),
    # Split-phase EPS (L1/L2)
    LuxPowerSensorEntityDescription(
        key="eps_l1_voltage",
        translation_key="eps_l1_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_eps_l1,
        supported_fn=_split_phase_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_l2_voltage",
        translation_key="eps_l2_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_eps_l2,
        supported_fn=_split_phase_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_l1_active_power",
        translation_key="eps_l1_active_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_eps_l1,
        supported_fn=_split_phase_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_l2_active_power",
        translation_key="eps_l2_active_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_eps_l2,
        supported_fn=_split_phase_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_l1_apparent_power",
        translation_key="eps_l1_apparent_power",
        device_class=SensorDeviceClass.APPARENT_POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
        value_fn=lambda d: d.s_eps_l1,
        supported_fn=_split_phase_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_l2_apparent_power",
        translation_key="eps_l2_apparent_power",
        device_class=SensorDeviceClass.APPARENT_POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
        value_fn=lambda d: d.s_eps_l2,
        supported_fn=_split_phase_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_l1_energy_today",
        translation_key="eps_l1_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_eps_l1_day,
        supported_fn=_split_phase_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_l2_energy_today",
        translation_key="eps_l2_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_eps_l2_day,
        supported_fn=_split_phase_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_l1_energy_total",
        translation_key="eps_l1_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_eps_l1_all,
        supported_fn=_split_phase_eps,
    ),
    LuxPowerSensorEntityDescription(
        key="eps_l2_energy_total",
        translation_key="eps_l2_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_eps_l2_all,
        supported_fn=_split_phase_eps,
    ),
    # Generator
    LuxPowerSensorEntityDescription(
        key="generator_voltage",
        translation_key="generator_voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value_fn=lambda d: d.v_gen,
        supported_fn=_generator,
    ),
    LuxPowerSensorEntityDescription(
        key="generator_frequency",
        translation_key="generator_frequency",
        device_class=SensorDeviceClass.FREQUENCY,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfFrequency.HERTZ,
        value_fn=lambda d: d.f_gen,
        supported_fn=_generator,
    ),
    LuxPowerSensorEntityDescription(
        key="generator_power",
        translation_key="generator_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value_fn=lambda d: d.p_gen,
        supported_fn=_generator,
    ),
    LuxPowerSensorEntityDescription(
        key="generator_energy_today",
        translation_key="generator_energy_today",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_gen_day,
        supported_fn=_generator,
    ),
    LuxPowerSensorEntityDescription(
        key="generator_energy_total",
        translation_key="generator_energy_total",
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        value_fn=lambda d: d.e_gen_all,
        supported_fn=_generator,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LuxPowerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up LuxPower sensor entities based on model capabilities."""
    hub = entry.runtime_data
    caps = hub.model.capabilities
    async_add_entities(
        LuxPowerSensorEntity(hub.telemetry, description)
        for description in SENSOR_DESCRIPTIONS
        if description.supported_fn(caps)
    )


class LuxPowerSensorEntity(LuxPowerEntity[LuxPowerTelemetryCoordinator], SensorEntity):
    """Representation of a LuxPower inverter sensor."""

    entity_description: LuxPowerSensorEntityDescription

    def __init__(
        self,
        coordinator: LuxPowerTelemetryCoordinator,
        description: LuxPowerSensorEntityDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    @override
    def native_value(self) -> StateType:
        """Return the current sensor value."""
        return self.entity_description.value_fn(self.coordinator.data)
