"""DataUpdateCoordinators and shared TCP hub for LuxPower inverters."""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime, timedelta
import logging
from typing import Any, Literal, NoReturn, override

from pyluxpower import (
    BaseInverterModel,
    HoldingState,
    HoldRegister,
    InputData,
    LuxPowerClient,
    LuxPowerCommandError,
    LuxPowerConnectionError,
    LuxPowerError,
    LuxPowerTimeoutError,
    TimeSlot,
    TimeSlotType,
    get_inverter_model,
)

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .const import (
    CONNECT_TIMEOUT,
    DEFAULT_HOLDINGS_SCAN_INTERVAL,
    DOMAIN,
    RECONNECT_BACKOFF_INITIAL,
    RECONNECT_BACKOFF_MAX,
)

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
        self._connect_lock = asyncio.Lock()
        self._pending_reconnect_sync: set[DataUpdateCoordinator[Any]] = set()
        self._reconnect_refresh_scheduled: set[DataUpdateCoordinator[Any]] = set()
        self._reconnect_attempts = 0
        self._unsub_reconnect: CALLBACK_TYPE | None = None
        self.next_reconnect_at: datetime | None = None
        self.reconnect_count = 0
        self.timeout_count = 0
        self.telemetry_consecutive_errors = 0
        self.holdings_consecutive_errors = 0
        self.last_disconnect_reason: str | None = None
        self.last_command_error: str | None = None
        self.last_packet_at: datetime | None = None
        self.last_poll_at: datetime | None = None
        self.last_telemetry_poll_at: datetime | None = None
        self.last_holdings_poll_at: datetime | None = None
        self.last_update_source: Literal["push", "polling"] | None = None
        self.telemetry_last_update_source: Literal["push", "polling"] | None = None
        self.holdings_last_update_source: (
            Literal["push", "polling", "command"] | None
        ) = None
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

    @property
    def reconnect_attempts(self) -> int:
        """Return the current consecutive reconnect attempt count."""
        return self._reconnect_attempts

    @property
    def is_reconnect_scheduled(self) -> bool:
        """Return True while a hub-managed reconnect timer is pending."""
        return self._unsub_reconnect is not None

    @callback
    def cancel_reconnect_timer(self) -> None:
        """Cancel any pending scheduled reconnect attempt."""
        if self._unsub_reconnect is not None:
            self._unsub_reconnect()
            self._unsub_reconnect = None
        self.next_reconnect_at = None

    @callback
    def reset_reconnect_backoff(self) -> None:
        """Reset reconnect backoff state after successful communication."""
        self._reconnect_attempts = 0
        self.cancel_reconnect_timer()

    def _next_backoff_delay(self) -> int:
        self._reconnect_attempts += 1
        exponent = min(self._reconnect_attempts - 1, 10)
        return min(RECONNECT_BACKOFF_INITIAL << exponent, RECONNECT_BACKOFF_MAX)

    @callback
    def _handle_reconnect_timer(self, _now: datetime) -> None:
        self._unsub_reconnect = None
        self.next_reconnect_at = None
        target: DataUpdateCoordinator[Any] = (
            self.holdings
            if not self.telemetry.has_listeners and self.holdings.has_listeners
            else self.telemetry
        )
        self.hass.async_create_task(target.async_refresh(), eager_start=False)

    @callback
    def _schedule_reconnect(self) -> None:
        if self._unsub_reconnect is not None:
            return
        delay = self._next_backoff_delay()
        self.next_reconnect_at = dt_util.utcnow() + timedelta(seconds=delay)
        self.telemetry.cancel_scheduled_refresh()
        self.holdings.cancel_scheduled_refresh()
        _LOGGER.debug("Scheduling reconnect for inverter %s in %ss", self.serial, delay)
        self._unsub_reconnect = async_call_later(
            self.hass,
            delay,
            self._handle_reconnect_timer,
        )

    @callback
    def record_telemetry_update(self, source: Literal["push", "polling"]) -> None:
        """Record a successful telemetry update from push or active polling."""
        now = dt_util.utcnow()
        self.last_packet_at = now
        self.telemetry_consecutive_errors = 0
        self._pending_reconnect_sync.discard(self.telemetry)
        self.last_update_source = source
        self.telemetry_last_update_source = source
        if source == "polling":
            self.last_poll_at = now
            self.last_telemetry_poll_at = now

    @callback
    def record_holdings_update(
        self, source: Literal["push", "polling", "command"]
    ) -> None:
        """Record a successful holdings update from push, polling, or command."""
        now = dt_util.utcnow()
        self.last_packet_at = now
        self.holdings_consecutive_errors = 0
        self.holdings_last_update_source = source
        if source == "polling":
            self.last_poll_at = now
            self.last_holdings_poll_at = now
            self.last_update_source = "polling"
            self._pending_reconnect_sync.discard(self.holdings)
        elif source == "push":
            self.last_update_source = "push"

    @callback
    def record_error(
        self,
        err: Exception | None,
        *,
        source: Literal["telemetry", "holdings", "both"] = "both",
    ) -> None:
        """Record a connection, timeout, or command error."""
        if source in ("telemetry", "both"):
            self.telemetry_consecutive_errors += 1
        if source in ("holdings", "both"):
            self.holdings_consecutive_errors += 1
        if isinstance(err, LuxPowerTimeoutError):
            self.timeout_count += 1

    @callback
    def _handle_disconnect(self, exc: Exception | None) -> None:
        _LOGGER.debug("Inverter %s disconnected: %s", self.serial, exc)
        self.record_error(exc, source="both")
        err = exc or LuxPowerConnectionError("Disconnected from inverter")
        self.last_disconnect_reason = str(err)
        self._mark_coordinators_unavailable(err)
        self._schedule_reconnect()

    async def async_ensure_connected(self) -> bool:
        """Ensure the shared TCP client is connected; return True if reconnected."""
        async with self._connect_lock:
            if self.client.connected:
                self._has_connected = True
                return False
            reconnected = self._has_connected
            await self.client.connect()
            self._has_connected = True
            if reconnected:
                self.reconnect_count += 1
                self._pending_reconnect_sync = {self.telemetry, self.holdings}
                self._reconnect_refresh_scheduled.clear()
            return reconnected

    async def async_handle_transport_error(
        self,
        err: LuxPowerError,
        *,
        exclude: DataUpdateCoordinator[Any] | None = None,
    ) -> None:
        """Disconnect shared socket, mark unavailable, and schedule reconnect."""
        if isinstance(err, LuxPowerConnectionError | LuxPowerTimeoutError):
            self.last_disconnect_reason = str(err)
            await self.client.disconnect()
            self._mark_coordinators_unavailable(err, exclude=exclude)
            if self._has_connected:
                self._schedule_reconnect()

    async def async_handle_poll_error(
        self,
        err: LuxPowerError,
        *,
        source: DataUpdateCoordinator[Any] | None = None,
    ) -> NoReturn:
        """Handle a polling error and raise a translated UpdateFailed."""
        error_source: Literal["telemetry", "holdings"] = (
            "telemetry" if source is self.telemetry else "holdings"
        )
        self.record_error(err, source=error_source)
        if isinstance(err, LuxPowerCommandError):
            self.last_command_error = str(err)
        await self.async_handle_transport_error(err, exclude=source)
        raise UpdateFailed(
            translation_domain=DOMAIN,
            translation_key="update_failed",
            translation_placeholders={"error": str(err)},
        ) from err

    @callback
    def is_reconnect_sync_pending(
        self, coordinator: DataUpdateCoordinator[Any]
    ) -> bool:
        """Return True if coordinator still awaits a full sync after reconnect."""
        return coordinator in self._pending_reconnect_sync

    @callback
    def schedule_reconnect_refresh(
        self, *, exclude: DataUpdateCoordinator[Any]
    ) -> None:
        """Trigger immediate full refresh on unsynced sibling coordinator(s)."""
        coordinators: tuple[DataUpdateCoordinator[Any], ...] = (
            self.telemetry,
            self.holdings,
        )
        for coordinator in coordinators:
            if (
                coordinator is not exclude
                and coordinator in self._pending_reconnect_sync
                and coordinator not in self._reconnect_refresh_scheduled
            ):
                self._reconnect_refresh_scheduled.add(coordinator)
                self.hass.async_create_task(
                    coordinator.async_refresh(), eager_start=False
                )

    async def async_shutdown(self) -> None:
        """Shut down both coordinators and close the shared TCP client."""
        self.cancel_reconnect_timer()
        await self.telemetry.async_shutdown()
        await self.holdings.async_shutdown()
        await self.client.disconnect()


class _DeduplicatingCoordinator[DataT](DataUpdateCoordinator[DataT]):
    """Coordinator that deduplicates notifications against last notified state."""

    def __init__(
        self,
        hass: HomeAssistant,
        hub: LuxPowerHub,
        *,
        name: str,
        update_interval: timedelta,
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=name,
            update_interval=update_interval,
            always_update=True,
        )
        self.hub = hub
        self._last_notified_success: bool | None = None
        self._last_notified_data: DataT | None = None

    @property
    def has_listeners(self) -> bool:
        """Return True when at least one listener is subscribed."""
        return bool(self._listeners)

    @callback
    def cancel_scheduled_refresh(self) -> None:
        """Cancel any pending periodic poll timer."""
        self._async_unsub_refresh()

    @override
    @callback
    def _schedule_refresh(self) -> None:
        """Skip periodic polling while hub reconnect backoff owns retries."""
        if self.hub.is_reconnect_scheduled:
            self._async_unsub_refresh()
            return
        super()._schedule_refresh()

    @override
    @callback
    def async_update_listeners(self) -> None:
        """Notify listeners only when state changed since last notification."""
        if (
            self._last_notified_success == self.last_update_success
            and self._last_notified_data == self.data
        ):
            return
        self._last_notified_success = self.last_update_success
        self._last_notified_data = self.data
        super().async_update_listeners()

    @override
    @callback
    def _async_refresh_finished(self) -> None:
        """Ensure failed refreshes notify listeners if a mid-poll push succeeded."""
        if not self.last_update_success:
            self.async_update_listeners()


class LuxPowerTelemetryCoordinator(_DeduplicatingCoordinator[InputData]):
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
            hub,
            name=f"{DOMAIN}_{hub.serial}_telemetry",
            update_interval=timedelta(seconds=scan_interval),
        )
        self._push_generation = 0

    @callback
    def async_handle_push(self, inputs: InputData) -> None:
        """Handle pushed telemetry, resetting the fallback polling timer."""
        self._push_generation += 1
        self.hub.reset_reconnect_backoff()
        self.hub.record_telemetry_update("push")
        self.async_set_updated_data(inputs)
        self.hub.schedule_reconnect_refresh(exclude=self)

    @override
    async def _async_update_data(self) -> InputData:
        self.hub.cancel_reconnect_timer()
        start_generation = self._push_generation
        try:
            await self.hub.async_ensure_connected()
            inputs = await self.hub.client.poll_inputs()
        except LuxPowerError as err:
            await self.hub.async_handle_poll_error(err, source=self)

        self.hub.reset_reconnect_backoff()
        self.hub.record_telemetry_update("polling")
        self.hub.schedule_reconnect_refresh(exclude=self)
        if self._push_generation != start_generation and self.data is not None:
            return self.data
        return inputs


class LuxPowerHoldingsCoordinator(_DeduplicatingCoordinator[HoldingState]):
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
            hub,
            name=f"{DOMAIN}_{hub.serial}_holdings",
            update_interval=timedelta(seconds=scan_interval),
        )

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
        self.hub.record_holdings_update("push")
        if all(self.data.registers.get(reg) == val for reg, val in updates.items()):
            return
        merged = dict(self.data.registers)
        merged.update(updates)
        self._publish_holdings(HoldingState(merged))

    @override
    async def _async_update_data(self) -> HoldingState:
        try:
            await self.hub.async_ensure_connected()
            holdings = await self.hub.client.read_all_holdings()
        except LuxPowerError as err:
            await self.hub.async_handle_poll_error(err, source=self)

        self.hub.reset_reconnect_backoff()
        self.hub.record_holdings_update("polling")
        self.hub.schedule_reconnect_refresh(exclude=self)
        return HoldingState(dict(holdings.registers))

    async def _run_command(
        self, action: Callable[[LuxPowerClient], Awaitable[object]]
    ) -> None:
        try:
            await self.hub.async_ensure_connected()
            await action(self.hub.client)
        except LuxPowerError as err:
            self.hub.record_error(err, source="holdings")
            self.hub.last_command_error = str(err)
            await self.hub.async_handle_transport_error(err)
            if (
                isinstance(err, LuxPowerCommandError)
                and not self.hub.is_reconnect_sync_pending(self)
                and self.data is not None
                and self.last_update_success
            ):
                self._publish_holdings(
                    HoldingState(dict(self.hub.client.holdings.registers))
                )
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err

        self.hub.record_holdings_update("command")

        if self.hub.is_reconnect_sync_pending(self) or not self.last_update_success:
            await self.async_refresh()
            self.hub.schedule_reconnect_refresh(exclude=self)
            return

        self.hub.schedule_reconnect_refresh(exclude=self)
        if self.data is not None:
            self._publish_holdings(
                HoldingState(dict(self.hub.client.holdings.registers))
            )

    async def async_set_switch(
        self, setter: Callable[[LuxPowerClient, bool], Awaitable[int]], enable: bool
    ) -> None:
        """Execute a boolean switch command and refresh cached holding state."""
        await self._run_command(lambda client: setter(client, enable))

    async def async_write_holding(self, register: HoldRegister, value: int) -> None:
        """Write an integer holding register value."""
        await self._run_command(lambda client: client.write_holding(register, value))

    async def async_set_time_slot(
        self, slot_type: TimeSlotType, slot: int, time_slot: TimeSlot
    ) -> None:
        """Write a schedule time slot."""
        await self._run_command(
            lambda client: client.set_time_slot(slot_type, slot, time_slot)
        )

    async def async_sync_time(self, now: datetime) -> None:
        """Synchronize inverter clock with local Home Assistant time."""
        await self._run_command(lambda client: client.sync_time(now=now))
