"""Base entity class for LuxPower Inverters."""

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import LuxPowerHoldingsCoordinator, LuxPowerTelemetryCoordinator


class LuxPowerEntity[
    CoordinatorT: LuxPowerTelemetryCoordinator | LuxPowerHoldingsCoordinator
](CoordinatorEntity[CoordinatorT]):
    """Shared base entity linking all platforms to one LuxPower inverter device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: CoordinatorT, key: str) -> None:
        super().__init__(coordinator)
        hub = coordinator.hub
        self._attr_unique_id = f"{hub.serial}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, hub.serial)},
            manufacturer="LuxPower",
            model=hub.model.display_name,
            name=f"{hub.model.display_name} ({hub.serial})",
            serial_number=hub.serial,
        )
