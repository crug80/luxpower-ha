"""Text platform for LuxPower inverter schedule time slots."""

from dataclasses import dataclass
import logging
from typing import override

from pyluxpower import LuxPowerProtocolError, TimeSlot, TimeSlotType

from homeassistant.components.text import TextEntity, TextEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import LuxPowerConfigEntry
from .const import DOMAIN
from .coordinator import LuxPowerHoldingsCoordinator
from .entity import LuxPowerEntity

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 1

TIME_SLOT_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d-([01]\d|2[0-3]):[0-5]\d$"


@dataclass(frozen=True, kw_only=True)
class LuxPowerTimeSlotDescription(TextEntityDescription):
    """Describe a LuxPower HH:MM-HH:MM time-slot text entity."""

    slot_type: TimeSlotType
    slot_index: int


TEXT_DESCRIPTIONS: tuple[LuxPowerTimeSlotDescription, ...] = tuple(
    LuxPowerTimeSlotDescription(
        key=f"{slot_type.value}_slot_{slot_index}",
        translation_key=f"{slot_type.value}_slot_{slot_index}",
        slot_type=slot_type,
        slot_index=slot_index,
        pattern=TIME_SLOT_PATTERN,
        entity_category=EntityCategory.CONFIG,
    )
    for slot_type in (
        TimeSlotType.AC_CHARGE,
        TimeSlotType.AC_FIRST,
        TimeSlotType.CHARGE_PRIORITY,
        TimeSlotType.FORCED_DISCHARGE,
    )
    for slot_index in (1, 2, 3)
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LuxPowerConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up LuxPower time-slot text entities."""
    coordinator = entry.runtime_data.holdings
    async_add_entities(
        LuxPowerTimeSlotEntity(coordinator, description)
        for description in TEXT_DESCRIPTIONS
    )


class LuxPowerTimeSlotEntity(LuxPowerEntity[LuxPowerHoldingsCoordinator], TextEntity):
    """Representation of a LuxPower schedule time slot."""

    entity_description: LuxPowerTimeSlotDescription

    def __init__(
        self,
        coordinator: LuxPowerHoldingsCoordinator,
        description: LuxPowerTimeSlotDescription,
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description
        self._last_invalid_error: str | None = None

    @property
    @override
    def native_value(self) -> str | None:
        """Return the current HH:MM-HH:MM time slot."""
        try:
            slot = self.coordinator.data.get_time_slot(
                self.entity_description.slot_type,
                self.entity_description.slot_index,
            )
        except (LuxPowerProtocolError, ValueError) as err:
            msg = str(err)
            if self._last_invalid_error != msg:
                self._last_invalid_error = msg
                _LOGGER.warning(
                    "Invalid time slot value for %s (%s): %s",
                    self.entity_description.key,
                    self.coordinator.hub.serial,
                    msg,
                )
            return None
        self._last_invalid_error = None
        return slot.format() if slot is not None else None

    @override
    async def async_set_value(self, value: str) -> None:
        """Validate and write a new HH:MM-HH:MM time slot."""
        try:
            time_slot = TimeSlot.from_str(value)
        except ValueError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="invalid_time_slot",
                translation_placeholders={"value": value},
            ) from err

        await self.coordinator.async_set_time_slot(
            self.entity_description.slot_type,
            self.entity_description.slot_index,
            time_slot,
        )
