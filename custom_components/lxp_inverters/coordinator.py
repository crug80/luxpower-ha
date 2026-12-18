"""DataUpdateCoordinators and shared TCP hub for LuxPower inverters."""

from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
import logging
from typing import Any, NoReturn, override

from pyluxpower import (
    BaseInverterModel,
    HoldingState,
    HoldRegister,
    InputData,
    LuxPowerClient,
    LuxPowerConnectionError,
    LuxPowerError,
    LuxPowerTimeoutError,
    TimeSlot,
    TimeSlotType,
    get_inverter_model,
)

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONNECT_TIMEOUT, DEFAULT_HOLDINGS_SCAN_INTERVAL, DOMAIN

_LOGGER = logging.getLogger(__name__)


class LuxPowerHub:
    """Shared LuxPower TCP client and paired telemetry/holdings coordinators."""

    def __init__(
        self,
        hass: HomeAssistant,
        *,
        host: str,
        port: int,
        datalog: str,
        serial: str,
        model_id: str,
        heartbeats: bool,
        scan_interval: int,
        holdings_scan_interval: int = DEFAULT_HOLDINGS_SCAN_INTERVAL,
    ) -> None:
        self.hass = hass
        self.host = host
        self.port = port
        self.datalog = datalog
        self.serial = serial
        self.model: BaseInverterModel = get_inverter_model(model_id)
        self._has_connected = False
        self.client = LuxPowerClient(
            host=host,
            port=port,
            datalog=datalog,
            serial=serial,
            model=self.model,
            heartbeats=heartbeats,
            connect_timeout=CONNECT_TIMEOUT,
            command_timeout=CONNECT_TIMEOUT,
            on_input_data=self._handle_input_push,
            on_holding_update=self._handle_holding_push,
            on_disconnect=self._handle_disconnect,
        )
        self.telemetry = LuxPowerTelemetryCoordinator(
            hass,
            self,
            scan_interval=scan_interval,
        )
        self.holdings = LuxPowerHoldingsCoordinator(
            hass,
            self,
            scan_interval=holdings_scan_interval,
        )

    @callback
    def _handle_input_push(self, inputs: InputData) -> None:
        self.telemetry.async_handle_push(inputs)

    @callback
    def _handle_holding_push(self, updates: dict[int, int]) -> None:
        self.holdings.async_handle_push(updates)

    @callback
    def _mark_coordinators_unavailable(
        self,
        err: Exception,
        *,
        exclude: DataUpdateCoordinator[Any] | None = None,
    ) -> None:
        coordinators: tuple[DataUpdateCoordinator[Any], ...] = (
            self.telemetry,
            self.holdings,
        )
        for coordinator in coordinators:
            if coordinator is not exclude:
                coordinator.async_set_update_error(err)

    @callback
    def _handle_disconnect(self, exc: Exception | None) -> None:
        _LOGGER.debug("Inverter %s disconnected: %s", self.serial, exc)
        err = exc or LuxPowerConnectionError("Disconnected from inverter")
        self._mark_coordinators_unavailable(err)

    async def async_ensure_connected(self) -> bool:
        """Ensure the shared TCP client is connected; return True if reconnected."""
        if self.client.connected:
            self._has_connected = True
            return False
        reconnected = self._has_connected
        await self.client.connect()
        self._has_connected = True
        return reconnected

    async def async_handle_transport_error(
        self,
        err: LuxPowerError,
        *,
        exclude: DataUpdateCoordinator[Any] | None = None,
    ) -> None:
        """Disconnect shared socket and mark coordinators unavailable on error."""
        if isinstance(err, LuxPowerConnectionError | LuxPowerTimeoutError):
            await self.client.disconnect()
            self._mark_coordinators_unavailable(err, exclude=exclude)

    async def async_handle_poll_error(
        self,
        err: LuxPowerError,
        *,
        source: DataUpdateCoordinator[Any] | None = None,
    ) -> NoReturn:
        """Handle a polling error and raise a translated UpdateFailed."""
        await self.async_handle_transport_error(err, exclude=source)
        raise UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="update_failed",
            translation_placeholders={"error": str(err)},
        ) from err

    @callback
    def schedule_reconnect_refresh(
        self, *, exclude: DataUpdateCoordinator[Any]
    ) -> None:
        """Trigger immediate full refresh on sibling coordinator(s) after reconnect."""
        coordinators: tuple[DataUpdateCoordinator[Any], ...] = (
            self.telemetry,
            self.holdings,
        )
        for coordinator in coordinators:
            if coordinator is not exclude:
                self.hass.async_create_task(coordinator.async_refresh())

    async def async_shutdown(self) -> None:
        """Shut down both coordinators and close the shared TCP client."""
        await self.telemetry.async_shutdown()
        await self.holdings.async_shutdown()
        await self.client.disconnect()


class LuxPowerTelemetryCoordinator(DataUpdateCoordinator[InputData]):
    """Coordinator managing real-time input push updates and fallback polling."""

    def __init__(
        self,
        hass: HomeAssistant,
        hub: LuxPowerHub,
        *,
        scan_interval: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{hub.serial}_telemetry",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.hub = hub
        self._last_polled_inputs: InputData | None = None

    @callback
    def async_handle_push(self, inputs: InputData) -> None:
        """Handle pushed telemetry, resetting the fallback polling timer."""
        if inputs is self._last_polled_inputs:
            self._last_polled_inputs = None
            return
        self.async_set_updated_data(inputs)

    @override
    async def _async_update_data(self) -> InputData:
        try:
            reconnected = await self.hub.async_ensure_connected()
            inputs = await self.hub.client.poll_inputs()
        except LuxPowerError as err:
            await self.hub.async_handle_poll_error(err, source=self)

        self._last_polled_inputs = inputs
        if reconnected:
            self.hub.schedule_reconnect_refresh(exclude=self)
        return inputs


class LuxPowerHoldingsCoordinator(DataUpdateCoordinator[HoldingState]):
    """Coordinator managing periodic holding sync, partial pushes, and writes."""

    def __init__(
        self,
        hass: HomeAssistant,
        hub: LuxPowerHub,
        *,
        scan_interval: int,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{hub.serial}_holdings",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.hub = hub

    @callback
    def _publish_holdings(self, holdings: HoldingState) -> None:
        """Update cached holding state without rescheduling periodic full polling."""
        self.data = holdings
        self.last_update_success = True
        self.async_update_listeners()

    @callback
    def async_handle_push(self, updates: dict[int, int]) -> None:
        """Merge a partial holding update without delaying the periodic full sync."""
        if self.data is None or not self.last_update_success:
            return
        current = self.data.registers
        if all(current.get(reg) == val for reg, val in updates.items()):
            return
        merged = dict(current)
        merged.update(updates)
        self._publish_holdings(HoldingState(merged))

    @override
    async def _async_update_data(self) -> HoldingState:
        try:
            reconnected = await self.hub.async_ensure_connected()
            holdings = await self.hub.client.read_all_holdings()
        except LuxPowerError as err:
            await self.hub.async_handle_poll_error(err, source=self)

        if reconnected:
            self.hub.schedule_reconnect_refresh(exclude=self)
        return HoldingState(dict(holdings.registers))

    async def _run_command(self, coro: Awaitable[object]) -> None:
        try:
            reconnected = await self.hub.async_ensure_connected()
            await coro
        except LuxPowerError as err:
            await self.hub.async_handle_transport_error(err)
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err

        if reconnected or not self.last_update_success:
            if reconnected:
                self.hub.schedule_reconnect_refresh(exclude=self)
            await self.async_refresh()
            return

        if self.data is not None:
            self._publish_holdings(
                HoldingState(dict(self.hub.client.holdings.registers))
            )

    async def async_set_switch(
        self, setter: Callable[[LuxPowerClient, bool], Awaitable[int]], enable: bool
    ) -> None:
        """Execute a boolean switch command and refresh cached holding state."""
        await self._run_command(setter(self.hub.client, enable))

    async def async_write_holding(self, register: HoldRegister, value: int) -> None:
        """Write an integer holding register value."""
        await self._run_command(self.hub.client.write_holding(register, value))

    async def async_set_time_slot(
        self, slot_type: TimeSlotType, slot: int, time_slot: TimeSlot
    ) -> None:
        """Write a schedule time slot."""
        await self._run_command(
            self.hub.client.set_time_slot(slot_type, slot, time_slot)
        )

    async def async_sync_time(self, now: datetime) -> None:
        """Synchronize inverter clock with local Home Assistant time."""
        await self._run_command(self.hub.client.sync_time(now=now))
