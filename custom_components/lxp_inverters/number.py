"""Number platform for LuxPower Inverters."""

from dataclasses import dataclass
from typing import override

from pyluxpower import SCALE_TENTH, HoldRegister

from homeassistant.components.number import (
    NumberDeviceClass,
    NumberEntity,
    NumberEntityDescription,
    NumberMode,
)
from homeassistant.const import PERCENTAGE, EntityCategory, UnitOfElectricPotential
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import LuxPowerConfigEntry
from .coordinator import LuxPowerHoldingsCoordinator
from .entity import LuxPowerEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class LuxPowerNumberEntityDescription(NumberEntityDescription):
    """Describe a controllable LuxPower numeric holding register."""

    register: HoldRegister
    scale: float = 1.0


NUMBER_DESCRIPTIONS: tuple[LuxPowerNumberEntityDescription, ...] = (
    LuxPowerNumberEntityDescription(
        key="system_charge_power_limit",
        translation_key="system_charge_power_limit",
        register=HoldRegister.CHARGE_POWER_PERCENT_CMD,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="system_discharge_power_limit",
        translation_key="system_discharge_power_limit",
        register=HoldRegister.DISCHG_POWER_PERCENT_CMD,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="ac_charge_power_limit",
        translation_key="ac_charge_power_limit",
        register=HoldRegister.AC_CHARGE_POWER_CMD,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="ac_charge_soc_limit",
        translation_key="ac_charge_soc_limit",
        register=HoldRegister.AC_CHARGE_SOC_LIMIT,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="charge_priority_power_limit",
        translation_key="charge_priority_power_limit",
        register=HoldRegister.CHARGE_PRIORITY_POWER_CMD,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="charge_priority_soc_limit",
        translation_key="charge_priority_soc_limit",
        register=HoldRegister.CHARGE_PRIORITY_SOC_LIMIT,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="forced_discharge_power_limit",
        translation_key="forced_discharge_power_limit",
        register=HoldRegister.FORCED_DISCHG_POWER_CMD,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="forced_discharge_soc_limit",
        translation_key="forced_discharge_soc_limit",
        register=HoldRegister.FORCED_DISCHG_SOC_LIMIT,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="feed_in_grid_power_limit",
        translation_key="feed_in_grid_power_limit",
        register=HoldRegister.FEED_IN_GRID_POWER_PERCENT,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="discharge_cutoff_soc",
        translation_key="discharge_cutoff_soc",
        register=HoldRegister.DISCHG_CUT_OFF_SOC_EOD,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="eps_discharge_cutoff_soc",
        translation_key="eps_discharge_cutoff_soc",
        register=HoldRegister.EPS_DISCHG_CUTOFF_SOC_EOD,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="ac_charge_start_soc",
        translation_key="ac_charge_start_soc",
        register=HoldRegister.AC_CHARGE_START_SOC_LIMIT,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="ac_charge_end_soc",
        translation_key="ac_charge_end_soc",
        register=HoldRegister.AC_CHARGE_END_SOC_LIMIT,
        native_min_value=0,
        native_max_value=100,
        native_step=1,
        native_unit_of_measurement=PERCENTAGE,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="ac_charge_start_voltage",
        translation_key="ac_charge_start_voltage",
        register=HoldRegister.AC_CHARGE_START_BATTERY_VOLTAGE,
        scale=SCALE_TENTH,
        device_class=NumberDeviceClass.VOLTAGE,
        native_min_value=0.0,
        native_max_value=60.0,
        native_step=0.1,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
    LuxPowerNumberEntityDescription(
        key="ac_charge_end_voltage",
        translation_key="ac_charge_end_voltage",
        register=HoldRegister.AC_CHARGE_END_BATTERY_VOLTAGE,
        scale=SCALE_TENTH,
        device_class=NumberDeviceClass.VOLTAGE,
        native_min_value=0.0,
        native_max_value=60.0,
        native_step=0.1,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        mode=NumberMode.BOX,
        entity_category=EntityCategory.CONFIG,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LuxPowerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up LuxPower number entities."""
    coordinator = entry.runtime_data.holdings
    async_add_entities(
        LuxPowerNumberEntity(coordinator, description)
        for description in NUMBER_DESCRIPTIONS
    )


class LuxPowerNumberEntity(LuxPowerEntity[LuxPowerHoldingsCoordinator], NumberEntity):
    """Representation of a LuxPower inverter numeric setting."""

    entity_description: LuxPowerNumberEntityDescription

    def __init__(
        self,
        coordinator: LuxPowerHoldingsCoordinator,
        description: LuxPowerNumberEntityDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    @override
    def native_value(self) -> float | None:
        """Return the current setting value."""
        raw = self.coordinator.data.get(self.entity_description.register)
        if raw is None:
            return None
        return raw / self.entity_description.scale

    @override
    async def async_set_native_value(self, value: float) -> None:
        """Write the new numeric setting to the inverter."""
        raw = round(value * self.entity_description.scale)
        await self.coordinator.async_write_holding(
            self.entity_description.register, raw
        )
