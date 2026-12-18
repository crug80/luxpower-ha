"""Binary sensor platform for read-only LuxPower diagnostic flags."""

from collections.abc import Callable
from dataclasses import dataclass
from typing import override

from pyluxpower import HoldingState

from homeassistant.components.binary_sensor import (
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import LuxPowerConfigEntry
from .coordinator import LuxPowerHoldingsCoordinator
from .entity import LuxPowerEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class LuxPowerBinarySensorEntityDescription(BinarySensorEntityDescription):
    """Describe a read-only LuxPower diagnostic binary sensor."""

    value_fn: Callable[[HoldingState], bool | None]


BINARY_SENSOR_DESCRIPTIONS: tuple[LuxPowerBinarySensorEntityDescription, ...] = (
    LuxPowerBinarySensorEntityDescription(
        key="ovf_load_derate",
        translation_key="ovf_load_derate",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: (
            f.ovf_load_derate_en if (f := h.register_21_flags()) else None
        ),
    ),
    LuxPowerBinarySensorEntityDescription(
        key="drms",
        translation_key="drms",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: f.drms_en if (f := h.register_21_flags()) else None,
    ),
    LuxPowerBinarySensorEntityDescription(
        key="lvrt",
        translation_key="lvrt",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: f.lvrt_en if (f := h.register_21_flags()) else None,
    ),
    LuxPowerBinarySensorEntityDescription(
        key="anti_island",
        translation_key="anti_island",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: f.anti_island_en if (f := h.register_21_flags()) else None,
    ),
    LuxPowerBinarySensorEntityDescription(
        key="neutral_detect",
        translation_key="neutral_detect",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: (
            f.neutral_detect_en if (f := h.register_21_flags()) else None
        ),
    ),
    LuxPowerBinarySensorEntityDescription(
        key="grid_on_power_soft_start",
        translation_key="grid_on_power_soft_start",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: (
            f.grid_on_power_ss_en if (f := h.register_21_flags()) else None
        ),
    ),
    LuxPowerBinarySensorEntityDescription(
        key="seamless_eps_switching",
        translation_key="seamless_eps_switching",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: f.sw_seamless_en if (f := h.register_21_flags()) else None,
    ),
    LuxPowerBinarySensorEntityDescription(
        key="standby_mode",
        translation_key="standby_mode",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: f.set_to_standby if (f := h.register_21_flags()) else None,
    ),
    LuxPowerBinarySensorEntityDescription(
        key="iso_detection",
        translation_key="iso_detection",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: f.iso_en if (f := h.register_21_flags()) else None,
    ),
    LuxPowerBinarySensorEntityDescription(
        key="gfci_detection",
        translation_key="gfci_detection",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: f.gfci_en if (f := h.register_21_flags()) else None,
    ),
    LuxPowerBinarySensorEntityDescription(
        key="dci_detection",
        translation_key="dci_detection",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: f.dci_en if (f := h.register_21_flags()) else None,
    ),
    LuxPowerBinarySensorEntityDescription(
        key="pv_grid_off",
        translation_key="pv_grid_off",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: (
            f.ub_pv_grid_off_en if (f := h.register_110_flags()) else None
        ),
    ),
    LuxPowerBinarySensorEntityDescription(
        key="micro_grid",
        translation_key="micro_grid",
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
        value_fn=lambda h: (
            f.ub_micro_grid_en if (f := h.register_110_flags()) else None
        ),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LuxPowerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up LuxPower diagnostic binary sensors."""
    coordinator = entry.runtime_data.holdings
    async_add_entities(
        LuxPowerBinarySensorEntity(coordinator, description)
        for description in BINARY_SENSOR_DESCRIPTIONS
    )


class LuxPowerBinarySensorEntity(
    LuxPowerEntity[LuxPowerHoldingsCoordinator], BinarySensorEntity
):
    """Read-only diagnostic binary sensor for LuxPower register flags."""

    entity_description: LuxPowerBinarySensorEntityDescription

    def __init__(
        self,
        coordinator: LuxPowerHoldingsCoordinator,
        description: LuxPowerBinarySensorEntityDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    @override
    def is_on(self) -> bool | None:
        """Return whether the flag bit is enabled."""
        return self.entity_description.value_fn(self.coordinator.data)
