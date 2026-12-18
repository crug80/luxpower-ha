"""Base entity class for LuxPower Inverters."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import LuxPowerCoordinator


class LuxPowerEntity(CoordinatorEntity[LuxPowerCoordinator]):
    """Shared base entity linking all platforms to one LuxPower inverter device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: LuxPowerCoordinator, key: str) -> None:
        super().__init__(coordinator)
        self._attr_unique_id = f"{coordinator.serial}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, coordinator.serial)},
            manufacturer="LuxPower",
            model=coordinator.model.display_name,
            name=f"{coordinator.model.display_name} ({coordinator.serial})",
            serial_number=coordinator.serial,
        )
