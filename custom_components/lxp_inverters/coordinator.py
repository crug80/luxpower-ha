"""DataUpdateCoordinator for LuxPower inverters."""

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
import logging
from typing import override

from pyluxpower import (
    BaseInverterModel,
    HoldingState,
    HoldRegister,
    InputData,
    LuxPowerClient,
    LuxPowerError,
    TimeSlot,
    TimeSlotType,
    get_inverter_model,
)

from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONNECT_TIMEOUT, DOMAIN

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class LuxPowerData:
    """Combined telemetry and holding state snapshot for a LuxPower inverter."""

    inputs: InputData
    holdings: HoldingState


class LuxPowerCoordinator(DataUpdateCoordinator[LuxPowerData]):
    """Coordinator managing TCP push updates, polling, and write commands."""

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
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=f"{DOMAIN}_{serial}",
            update_interval=timedelta(seconds=scan_interval),
        )
        self.host = host
        self.port = port
        self.datalog = datalog
        self.serial = serial
        self.model: BaseInverterModel = get_inverter_model(model_id)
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

    @callback
    def _handle_input_push(self, inputs: InputData) -> None:
        holdings = (
            HoldingState(dict(self.client.holdings.registers))
            if self.data is None
            else HoldingState(dict(self.data.holdings.registers))
        )
        self.async_set_updated_data(LuxPowerData(inputs=inputs, holdings=holdings))

    @callback
    def _handle_holding_push(self, updates: dict[int, int]) -> None:
        if self.data is None:
            return
        merged = dict(self.data.holdings.registers)
        merged.update(updates)
        self.async_set_updated_data(
            LuxPowerData(inputs=self.data.inputs, holdings=HoldingState(merged))
        )

    @callback
    def _handle_disconnect(self, exc: Exception | None) -> None:
        _LOGGER.debug("Inverter %s disconnected: %s", self.serial, exc)

    @override
    async def _async_update_data(self) -> LuxPowerData:
        try:
            if not self.client.connected:
                await self.client.connect()
            inputs = await self.client.poll_inputs()
            holdings = await self.client.read_all_holdings()
        except LuxPowerError as err:
            await self.client.disconnect()
            raise UpdateFailed(
                translation_domain=DOMAIN,
                translation_key="update_failed",
                translation_placeholders={"error": str(err)},
            ) from err

        return LuxPowerData(
            inputs=inputs,
            holdings=HoldingState(dict(holdings.registers)),
        )

    @override
    async def async_shutdown(self) -> None:
        await self.client.disconnect()
        await super().async_shutdown()

    async def _run_command(self, coro: Awaitable[object]) -> None:
        try:
            if not self.client.connected:
                await self.client.connect()
            await coro
        except LuxPowerError as err:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"error": str(err)},
            ) from err

        if self.data is not None:
            self.async_set_updated_data(
                LuxPowerData(
                    inputs=self.data.inputs,
                    holdings=HoldingState(dict(self.client.holdings.registers)),
                )
            )

    async def async_set_switch(
        self, setter: Callable[[LuxPowerClient, bool], Awaitable[int]], enable: bool
    ) -> None:
        """Execute a boolean switch command and refresh cached holding state."""
        await self._run_command(setter(self.client, enable))

    async def async_write_holding(self, register: HoldRegister, value: int) -> None:
        """Write an integer holding register value."""
        await self._run_command(self.client.write_holding(register, value))

    async def async_set_time_slot(
        self, slot_type: TimeSlotType, slot: int, time_slot: TimeSlot
    ) -> None:
        """Write a schedule time slot."""
        await self._run_command(self.client.set_time_slot(slot_type, slot, time_slot))

    async def async_sync_time(self, now: datetime) -> None:
        """Synchronize inverter clock with local Home Assistant time."""
        await self._run_command(self.client.sync_time(now=now))
