"""Switch platform for LuxPower Inverters."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, override

from pyluxpower import HoldingState, LuxPowerClient

from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import LuxPowerConfigEntry
from .coordinator import LuxPowerHoldingsCoordinator
from .entity import LuxPowerEntity

PARALLEL_UPDATES = 1


@dataclass(frozen=True, kw_only=True)
class LuxPowerSwitchEntityDescription(SwitchEntityDescription):
    """Describe a controllable LuxPower switch entity."""

    is_on_fn: Callable[[HoldingState], bool | None]
    setter: Callable[[LuxPowerClient, bool], Awaitable[int]]


SWITCH_DESCRIPTIONS: tuple[LuxPowerSwitchEntityDescription, ...] = (
    LuxPowerSwitchEntityDescription(
        key="ac_charge",
        translation_key="ac_charge",
        entity_category=EntityCategory.CONFIG,
        is_on_fn=lambda h: f.ac_charge_en if (f := h.register_21_flags()) else None,
        setter=lambda c, enable: c.set_ac_charge(enable),
    ),
    LuxPowerSwitchEntityDescription(
        key="charge_priority",
        translation_key="charge_priority",
        entity_category=EntityCategory.CONFIG,
        is_on_fn=lambda h: (
            f.charge_priority_en if (f := h.register_21_flags()) else None
        ),
        setter=lambda c, enable: c.set_charge_priority(enable),
    ),
    LuxPowerSwitchEntityDescription(
        key="forced_discharge",
        translation_key="forced_discharge",
        entity_category=EntityCategory.CONFIG,
        is_on_fn=lambda h: (
            f.forced_discharge_en if (f := h.register_21_flags()) else None
        ),
        setter=lambda c, enable: c.set_forced_discharge(enable),
    ),
    LuxPowerSwitchEntityDescription(
        key="eps_mode",
        translation_key="eps_mode",
        entity_category=EntityCategory.CONFIG,
        is_on_fn=lambda h: f.eps_en if (f := h.register_21_flags()) else None,
        setter=lambda c, enable: c.set_eps(enable),
    ),
    LuxPowerSwitchEntityDescription(
        key="feed_in_grid",
        translation_key="feed_in_grid",
        entity_category=EntityCategory.CONFIG,
        is_on_fn=lambda h: f.feed_in_grid_en if (f := h.register_21_flags()) else None,
        setter=lambda c, enable: c.set_feed_in_grid(enable),
    ),
    LuxPowerSwitchEntityDescription(
        key="fast_zero_export",
        translation_key="fast_zero_export",
        entity_category=EntityCategory.CONFIG,
        is_on_fn=lambda h: (
            f.fast_zero_export_en if (f := h.register_110_flags()) else None
        ),
        setter=lambda c, enable: c.set_fast_zero_export(enable),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LuxPowerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up LuxPower switch entities."""
    coordinator = entry.runtime_data.holdings
    async_add_entities(
        LuxPowerSwitchEntity(coordinator, description)
        for description in SWITCH_DESCRIPTIONS
    )


class LuxPowerSwitchEntity(LuxPowerEntity[LuxPowerHoldingsCoordinator], SwitchEntity):
    """Representation of a LuxPower inverter switch."""

    entity_description: LuxPowerSwitchEntityDescription

    def __init__(
        self,
        coordinator: LuxPowerHoldingsCoordinator,
        description: LuxPowerSwitchEntityDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    @override
    def is_on(self) -> bool | None:
        """Return whether the switch is enabled."""
        return self.entity_description.is_on_fn(self.coordinator.data)

    @override
    async def async_turn_on(self, **kwargs: Any) -> None:
        """Enable the feature on the inverter."""
        await self.coordinator.async_set_switch(self.entity_description.setter, True)

    @override
    async def async_turn_off(self, **kwargs: Any) -> None:
        """Disable the feature on the inverter."""
        await self.coordinator.async_set_switch(self.entity_description.setter, False)
