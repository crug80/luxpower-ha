"""Button platform for LuxPower Inverters."""

from typing import override

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from . import LuxPowerConfigEntry
from .coordinator import LuxPowerCoordinator
from .entity import LuxPowerEntity

SYNC_TIME_DESCRIPTION = ButtonEntityDescription(
    key="sync_time",
    translation_key="sync_time",
    entity_category=EntityCategory.CONFIG,
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LuxPowerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up LuxPower button entities."""
    coordinator = entry.runtime_data
    async_add_entities([LuxPowerSyncTimeButton(coordinator)])


class LuxPowerSyncTimeButton(LuxPowerEntity, ButtonEntity):
    """Button to synchronize the inverter internal clock."""

    entity_description = SYNC_TIME_DESCRIPTION

    def __init__(self, coordinator: LuxPowerCoordinator) -> None:
        super().__init__(coordinator, SYNC_TIME_DESCRIPTION.key)

    @override
    async def async_press(self) -> None:
        """Synchronize inverter clock with local Home Assistant time."""
        await self.coordinator.async_sync_time(dt_util.now())
