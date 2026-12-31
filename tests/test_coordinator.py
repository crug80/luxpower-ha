"""Tests for LuxPowerHub and split telemetry/holdings coordinators."""

import asyncio
from dataclasses import replace
from datetime import datetime, timedelta
import gc
from unittest.mock import MagicMock, patch
import warnings

from pyluxpower import (
    HoldingState,
    HoldRegister,
    LuxPowerCommandError,
    LuxPowerConnectionError,
    LuxPowerTimeoutError,
    TimeSlot,
    TimeSlotType,
)
import pytest
from pytest_homeassistant.common import MockConfigEntry, async_fire_time_changed

from custom_components.lxp_inverters.const import (
    DEFAULT_HOLDINGS_SCAN_INTERVAL,
    DOMAIN,
)
from custom_components.lxp_inverters.coordinator import LuxPowerHub
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.update_coordinator import UpdateFailed
from homeassistant.util import dt as dt_util
from tests.conftest import (
    TEST_CONFIG_DATA,
    TEST_DATALOG,
    TEST_HOST,
    TEST_MODEL,
    TEST_PORT,
    TEST_SERIAL,
    build_holding_state,
    build_input_data,
)


def _create_hub(hass: HomeAssistant) -> LuxPowerHub:
    return LuxPowerHub(
        hass,
        host=TEST_HOST,
        port=TEST_PORT,
        datalog=TEST_DATALOG,
        serial=TEST_SERIAL,
        model_id=TEST_MODEL,
        heartbeats=True,
        scan_interval=30,
    )


async def test_telemetry_pushes_do_not_starve_holdings_polling(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Frequent telemetry pushes reset input fallback polling but not holdings poll."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    assert hub.telemetry.update_interval == timedelta(seconds=30)
    assert DEFAULT_HOLDINGS_SCAN_INTERVAL == 900
    assert hub.holdings.update_interval == timedelta(minutes=15)
    assert mock_client.poll_inputs.await_count == 1
    assert mock_client.read_all_holdings.await_count == 1

    on_input = mock_client.init_kwargs["on_input_data"]
    on_holding = mock_client.init_kwargs["on_holding_update"]

    # Simulate telemetry push every 20s past the 900s holdings interval.
    # DataUpdateCoordinator schedules refreshes using loop.time(), while
    # async_fire_time_changed compares (target - time.time()) against
    # (task.when() - loop.time()). Advance both clocks together so elapsed
    # time is counted once.
    base_wall = dt_util.utcnow()
    base_loop_time = hass.loop.time()
    elapsed = 0.0
    steps = DEFAULT_HOLDINGS_SCAN_INTERVAL // 20
    with (
        patch.object(hass.loop, "time", side_effect=lambda: base_loop_time + elapsed),
        patch("time.time", side_effect=lambda: base_wall.timestamp() + elapsed),
    ):
        # Reschedule both coordinators against the patched clock starting at t=0
        hub.telemetry.async_set_updated_data(hub.telemetry.data)
        hub.holdings.async_set_updated_data(hub.holdings.data)
        for step in range(1, steps + 1):
            elapsed += 20.0
            now = base_wall + timedelta(seconds=elapsed)
            async_fire_time_changed(hass, now)
            await hass.async_block_till_done()
            on_input(replace(build_input_data(), soc=29 + step))
            await hass.async_block_till_done()

    # Fallback input poll stayed suppressed while holdings poll ran on schedule
    assert mock_client.poll_inputs.await_count == 1
    assert mock_client.read_all_holdings.await_count == 2
    assert hub.telemetry.data.soc == 29 + steps

    # Holding partial push updates data without rescheduling periodic poll
    original_unsub = hub.holdings._unsub_refresh
    assert original_unsub is not None
    on_holding({21: 256})
    assert hub.holdings.data.get(21) == 256
    assert hub.holdings._unsub_refresh is original_unsub

    # Write command updates cached state without rescheduling periodic poll
    await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
    assert hub.holdings._unsub_refresh is original_unsub

    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()


async def test_tcp_disconnect_marks_entities_unavailable_and_recovers(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """TCP disconnect marks entities unavailable immediately until reconnect."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    pv_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{TEST_SERIAL}_pv_power"
    )
    eps_entity_id = entity_registry.async_get_entity_id(
        "switch", DOMAIN, f"{TEST_SERIAL}_eps_mode"
    )
    assert pv_entity_id is not None
    assert eps_entity_id is not None

    assert hub.telemetry.last_update_success is True
    assert hub.holdings.last_update_success is True
    pv_state = hass.states.get(pv_entity_id)
    eps_state = hass.states.get(eps_entity_id)
    assert pv_state is not None and pv_state.state == "276"
    assert eps_state is not None and eps_state.state == STATE_ON

    # Simulate unexpected TCP disconnect from pyluxpower reader loop
    mock_client.connected = False
    on_disconnect = mock_client.init_kwargs["on_disconnect"]
    on_disconnect(LuxPowerConnectionError("Connection closed by inverter"))
    await hass.async_block_till_done()

    assert hub.telemetry.last_update_success is False
    assert hub.holdings.last_update_success is False
    pv_state = hass.states.get(pv_entity_id)
    eps_state = hass.states.get(eps_entity_id)
    assert pv_state is not None and pv_state.state == STATE_UNAVAILABLE
    assert eps_state is not None and eps_state.state == STATE_UNAVAILABLE

    # Recovery via telemetry refresh reconnects and refreshes both coordinators
    await hub.telemetry.async_refresh()
    await hass.async_block_till_done()

    assert mock_client.connected is True
    assert hub.telemetry.last_update_success is True
    assert hub.holdings.last_update_success is True
    pv_state = hass.states.get(pv_entity_id)
    eps_state = hass.states.get(eps_entity_id)
    assert pv_state is not None and pv_state.state == "276"
    assert eps_state is not None and eps_state.state == STATE_ON

    await hass.config_entries.async_unload(mock_config_entry.entry_id)
    await hass.async_block_till_done()


async def test_push_dedup_and_disconnect_callback(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Test value-based dedup for polls, pushes, commands, and disconnect log."""
    hub = _create_hub(hass)
    assert hub.telemetry.always_update is True
    assert hub.holdings.always_update is True

    telemetry_notifications = 0
    holdings_notifications = 0

    def _on_telemetry() -> None:
        nonlocal telemetry_notifications
        telemetry_notifications += 1

    def _on_holdings() -> None:
        nonlocal holdings_notifications
        holdings_notifications += 1

    unsub_t = hub.telemetry.async_add_listener(_on_telemetry)
    unsub_h = hub.holdings.async_add_listener(_on_holdings)

    try:
        # Holding push before data is populated is ignored safely
        hub._handle_holding_push({21: 128})
        assert holdings_notifications == 0

        # Initial telemetry poll establishes connection and notifies listeners once
        mock_client.connected = False
        await hub.telemetry.async_refresh()
        mock_client.connect.assert_awaited_once()
        assert hub.telemetry.data.soc == 29
        assert telemetry_notifications == 1

        # Polling identical InputData triggers no listener notification
        await hub.telemetry.async_refresh()
        assert telemetry_notifications == 1

        # Identical telemetry push resets fallback timer without notifying listeners
        original_unsub = hub.telemetry._unsub_refresh
        assert original_unsub is not None
        hub._handle_input_push(build_input_data())
        assert hub.telemetry._unsub_refresh is not original_unsub
        assert telemetry_notifications == 1

        # Changed telemetry push updates data and notifies listeners
        changed_inputs = replace(build_input_data(), soc=42)
        hub._handle_input_push(changed_inputs)
        assert hub.telemetry.data is changed_inputs
        assert telemetry_notifications == 2

        # Polling identical HoldingState triggers no duplicate notifications
        await hub.holdings.async_refresh()
        assert holdings_notifications == 1
        await hub.holdings.async_refresh()
        assert holdings_notifications == 1

        # Command with unchanged holdings cache skips listener notification
        await hub.holdings.async_sync_time(datetime(2026, 12, 18, 12, 0, 0))
        assert holdings_notifications == 1

        # No-op holding push with unchanged value skips copy & listener notification
        current_reg_21 = hub.holdings.data.get(21)
        assert current_reg_21 is not None
        previous_holdings = hub.holdings.data
        hub._handle_holding_push({21: current_reg_21})
        assert hub.holdings.data is previous_holdings
        assert holdings_notifications == 1

        # Changed holding push merges and notifies listeners
        hub._handle_holding_push({21: current_reg_21 ^ 128})
        assert hub.holdings.data.get(21) == current_reg_21 ^ 128
        assert holdings_notifications == 2

        # Disconnect callback with None exception marks both coordinators unavailable
        hub._handle_disconnect(None)
        assert hub.telemetry.last_update_success is False
        assert hub.holdings.last_update_success is False
        assert isinstance(hub.telemetry.last_exception, LuxPowerConnectionError)
        assert isinstance(hub.holdings.last_exception, LuxPowerConnectionError)

        # Identical telemetry push while unavailable restores availability & notifies
        hub._handle_input_push(changed_inputs)
        assert hub.telemetry.last_update_success is True
        assert telemetry_notifications == 4  # +1 on disconnect, +1 on recovery
    finally:
        unsub_t()
        unsub_h()
        await hub.async_shutdown()

    mock_client.disconnect.assert_awaited()


async def test_error_isolation_and_reconnect_refresh(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Command errors keep socket open; transport errors disconnect and reconnect."""
    hub = _create_hub(hass)
    try:
        # Initial connect via telemetry poll
        mock_client.connected = False
        hub.telemetry.data = await hub.telemetry._async_update_data()
        hub.holdings.data = await hub.holdings._async_update_data()
        assert mock_client.connect.await_count == 1
        assert mock_client.poll_inputs.await_count == 1
        assert mock_client.read_all_holdings.await_count == 1

        # Already connected -> no extra connect()
        await hub.telemetry._async_update_data()
        assert mock_client.connect.await_count == 1

        # LuxPowerCommandError on holdings does NOT disconnect shared socket
        mock_client.disconnect.reset_mock()
        mock_client.read_all_holdings.side_effect = LuxPowerCommandError("rejected")
        with pytest.raises(UpdateFailed):
            await hub.holdings._async_update_data()
        mock_client.disconnect.assert_not_awaited()
        assert mock_client.connected is True
        assert hub.telemetry.last_update_success is True
        mock_client.read_all_holdings.side_effect = None

        # Timeout on telemetry disconnects socket and marks sibling unavailable
        mock_client.poll_inputs.side_effect = LuxPowerTimeoutError("timeout")
        with pytest.raises(UpdateFailed):
            await hub.telemetry._async_update_data()
        mock_client.disconnect.assert_awaited_once()
        assert mock_client.connected is False
        assert hub.holdings.last_update_success is False
        mock_client.poll_inputs.side_effect = None

        # Reconnect via telemetry poll triggers holdings refresh
        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.reset_mock()
        await hub.telemetry._async_update_data()
        await hass.async_block_till_done()
        assert mock_client.connected is True
        assert mock_client.poll_inputs.await_count == 1
        assert mock_client.read_all_holdings.await_count == 1
        assert hub.holdings.last_update_success is True

        # Connection error on holdings disconnects socket and marks sibling unavailable
        mock_client.disconnect.reset_mock()
        mock_client.read_all_holdings.side_effect = LuxPowerConnectionError("reset")
        with pytest.raises(UpdateFailed):
            await hub.holdings._async_update_data()
        mock_client.disconnect.assert_awaited_once()
        assert mock_client.connected is False
        assert hub.telemetry.last_update_success is False
        mock_client.read_all_holdings.side_effect = None

        # Reconnect via holdings poll triggers telemetry refresh
        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.reset_mock()
        await hub.holdings._async_update_data()
        await hass.async_block_till_done()
        assert mock_client.connected is True
        assert mock_client.read_all_holdings.await_count == 1
        assert mock_client.poll_inputs.await_count == 1
        assert hub.telemetry.last_update_success is True

        # Other command helpers + error translation
        await hub.holdings.async_set_switch(lambda c, en: c.set_ac_charge(en), True)
        await hub.holdings.async_set_time_slot(
            TimeSlotType.AC_CHARGE, 1, TimeSlot(1, 0, 2, 0)
        )
        await hub.holdings.async_sync_time(datetime(2026, 12, 18, 12, 0, 0))

        mock_client.write_holding.side_effect = LuxPowerCommandError("rejected")
        with pytest.raises(HomeAssistantError):
            await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        assert mock_client.connected is True
        assert hub.telemetry.last_update_success is True
        assert hub.holdings.last_update_success is True

        # Timeout error in command disconnects socket and marks both unavailable
        mock_client.disconnect.reset_mock()
        mock_client.write_holding.side_effect = LuxPowerTimeoutError("write timeout")
        with pytest.raises(HomeAssistantError):
            await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        mock_client.disconnect.assert_awaited_once()
        assert mock_client.connected is False
        assert hub.telemetry.last_update_success is False
        assert hub.holdings.last_update_success is False

        # Reconnect via write command immediately refreshes BOTH coordinators
        # even right after previous refreshes (bypasses 10s debouncer cooldown)
        mock_client.write_holding.side_effect = None
        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.reset_mock()
        await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        await hass.async_block_till_done()
        assert mock_client.poll_inputs.await_count == 1
        assert mock_client.read_all_holdings.await_count == 1
        assert hub.telemetry.last_update_success is True
        assert hub.holdings.last_update_success is True
    finally:
        await hub.async_shutdown()

    # Connected command when holdings.data is None on a fresh hub
    fresh = _create_hub(hass)
    try:
        mock_client.write_holding.side_effect = None
        mock_client.connected = True
        await fresh.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
    finally:
        await fresh.async_shutdown()


async def test_command_reconnect_does_not_publish_stale_holdings(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Command reconnect performs full read before marking holdings valid."""
    stale_holdings = HoldingState({21: 128})
    fresh_holdings = HoldingState({21: 0, int(HoldRegister.AC_CHARGE_POWER_CMD): 50})
    mock_client.holdings = stale_holdings
    mock_client.read_all_holdings.return_value = stale_holdings

    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    on_disconnect = mock_client.init_kwargs["on_disconnect"]
    on_holding = mock_client.init_kwargs["on_holding_update"]
    assert hub.holdings.data.get(21) == 128

    observed_states: list[tuple[bool, int | None]] = []
    unsub = hub.holdings.async_add_listener(
        lambda: observed_states.append(
            (hub.holdings.last_update_success, hub.holdings.data.get(21))
        )
    )

    try:
        # 2. Drop TCP connection -> both coordinators become unavailable
        mock_client.connected = False
        on_disconnect(LuxPowerConnectionError("Connection closed by inverter"))
        await hass.async_block_till_done()
        assert hub.holdings.last_update_success is False
        assert hub.telemetry.last_update_success is False

        # Partial push while unsynced must be ignored
        on_holding({21: 999})
        assert hub.holdings.last_update_success is False
        assert hub.holdings.data.get(21) == 128

        # 3. Register 21 changed externally to 0, while client.holdings stays stale
        mock_client.read_all_holdings.return_value = fresh_holdings

        async def _write_with_echo(reg: HoldRegister, val: int) -> int:
            on_holding({int(reg): val})
            return val

        mock_client.write_holding.side_effect = _write_with_echo
        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.reset_mock()
        observed_states.clear()

        # 4. Reconnect via writing another register
        await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        await hass.async_block_till_done()

        assert (True, 128) not in observed_states
        assert hub.holdings.data.get(21) == 0
        assert hub.holdings.last_update_success is True
        assert hub.telemetry.last_update_success is True
        assert mock_client.read_all_holdings.await_count == 1
        assert mock_client.poll_inputs.await_count == 1

        # If post-reconnect full read fails, stale cache must NOT be marked valid
        mock_client.connected = False
        on_disconnect(LuxPowerConnectionError("dropped again"))
        await hass.async_block_till_done()
        mock_client.read_all_holdings.side_effect = LuxPowerCommandError("read failed")
        mock_client.write_holding.side_effect = None
        await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        await hass.async_block_till_done()
        assert hub.holdings.last_update_success is False

        # Connected command while both pending refreshes holdings and telemetry
        mock_client.read_all_holdings.side_effect = None
        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.reset_mock()
        assert mock_client.connected is True
        await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        await hass.async_block_till_done()
        assert mock_client.read_all_holdings.await_count == 1
        assert mock_client.poll_inputs.await_count == 1
        assert hub.holdings.last_update_success is True
        assert hub.telemetry.last_update_success is True

        # Holdings-only error while connected refreshes holdings without polling inputs
        hub.holdings.async_set_update_error(LuxPowerCommandError("holdings only"))
        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.reset_mock()
        await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        await hass.async_block_till_done()
        assert mock_client.read_all_holdings.await_count == 1
        assert mock_client.poll_inputs.await_count == 0
        assert hub.holdings.last_update_success is True
    finally:
        unsub()
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()


async def test_disconnect_schedules_initial_reconnect_and_recovers(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Unexpected disconnect retries after 10s even with a long scan_interval."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=f"LXP 6K Hybrid ({TEST_SERIAL})",
        data={**TEST_CONFIG_DATA, "scan_interval": 300},
        unique_id=TEST_SERIAL,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    hub = entry.runtime_data
    on_disconnect = mock_client.init_kwargs["on_disconnect"]

    try:
        mock_client.connected = False
        mock_client.connect.reset_mock()
        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.reset_mock()

        on_disconnect(LuxPowerConnectionError("dropped"))
        first_unsub = hub._unsub_reconnect
        assert first_unsub is not None
        assert hub._reconnect_attempts == 1

        # Second disconnect while timer is pending is idempotent
        on_disconnect(LuxPowerConnectionError("dropped again"))
        assert hub._unsub_reconnect is first_unsub
        assert hub._reconnect_attempts == 1

        # Advance 10s -> initial reconnect fires well before 300s scan_interval
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=10))
        await hass.async_block_till_done()

        assert mock_client.connect.await_count == 1
        assert mock_client.poll_inputs.await_count == 1
        assert mock_client.read_all_holdings.await_count == 1
        assert hub.telemetry.last_update_success is True
        assert hub.holdings.last_update_success is True
        assert hub._reconnect_attempts == 0
        assert hub._unsub_reconnect is None
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_reconnect_exponential_backoff_and_reset(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Hub reconnect backoff scales exponentially capped at 300s and resets."""
    base_now = datetime(2026, 12, 31, 12, 0, 0, tzinfo=dt_util.UTC)
    hub = _create_hub(hass)
    try:
        with patch(
            "custom_components.lxp_inverters.coordinator.dt_util.utcnow",
            return_value=base_now,
        ):
            # Initial setup failure leaves reconnect scheduling to HA SETUP_RETRY
            mock_client.connected = False
            mock_client.connect.side_effect = LuxPowerConnectionError("unreachable")
            with pytest.raises(UpdateFailed) as exc_info:
                await hub.telemetry._async_update_data()
            assert exc_info.value.retry_after is None
            assert hub.is_reconnect_scheduled is False
            assert hub.next_reconnect_at is None

            # Restore connection for initial successful poll
            async def _connect() -> None:
                mock_client.connected = True

            mock_client.connect.side_effect = _connect
            await hub.telemetry._async_update_data()
            assert hub._has_connected is True
            assert hub._reconnect_attempts == 0

            # Consecutive transport failures scale 10 -> 20 -> 40 -> 80 -> 160 -> 300
            mock_client.poll_inputs.side_effect = LuxPowerTimeoutError("timeout")
            delays: list[float] = []
            for _ in range(7):
                with pytest.raises(UpdateFailed) as exc_info:
                    await hub.telemetry._async_update_data()
                assert exc_info.value.retry_after is None
                assert hub.is_reconnect_scheduled is True
                assert hub.next_reconnect_at is not None
                delays.append((hub.next_reconnect_at - base_now).total_seconds())
            assert delays == [10.0, 20.0, 40.0, 80.0, 160.0, 300.0, 300.0]

            # Holdings transport failure keeps existing timer and backoff counter
            pending_unsub = hub._unsub_reconnect
            mock_client.read_all_holdings.side_effect = LuxPowerConnectionError("reset")
            with pytest.raises(UpdateFailed) as exc_info:
                await hub.holdings._async_update_data()
            assert exc_info.value.retry_after is None
            assert hub._unsub_reconnect is pending_unsub
            assert hub._reconnect_attempts == 7
            mock_client.read_all_holdings.side_effect = None

            # Command error on telemetry does NOT schedule a reconnect timer
            mock_client.poll_inputs.side_effect = LuxPowerCommandError("bad frame")
            with pytest.raises(UpdateFailed) as exc_info:
                await hub.telemetry._async_update_data()
            assert exc_info.value.retry_after is None
            assert hub.is_reconnect_scheduled is False
            assert hub.next_reconnect_at is None

            # Full session sync (telemetry + holdings) resets backoff to 10s
            mock_client.poll_inputs.side_effect = None
            await hub.telemetry._async_update_data()
            assert hub._reconnect_attempts == 7
            await hass.async_block_till_done()
            assert hub._reconnect_attempts == 0
            assert hub.is_reconnect_scheduled is False

            mock_client.poll_inputs.side_effect = LuxPowerConnectionError("dropped")
            with pytest.raises(UpdateFailed) as exc_info:
                await hub.telemetry._async_update_data()
            assert exc_info.value.retry_after is None
            assert hub.is_reconnect_scheduled is True
            assert hub.next_reconnect_at == base_now + timedelta(seconds=10)
    finally:
        await hub.async_shutdown()


async def test_shutdown_cancels_pending_reconnect_timer(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Shutting down the hub cancels any pending reconnect timer."""
    hub = _create_hub(hass)
    mock_client.connected = False
    mock_client.connect.reset_mock()

    hub._handle_disconnect(LuxPowerConnectionError("dropped"))
    assert hub._unsub_reconnect is not None

    await hub.async_shutdown()
    assert hub._unsub_reconnect is None

    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=15))
    await hass.async_block_till_done()
    mock_client.connect.assert_not_awaited()


async def test_command_connect_failure_does_not_create_unawaited_coroutine(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Failed connect in _run_command never instantiates the client coroutine."""
    hub = _create_hub(hass)
    mock_client.connected = False
    mock_client.connect.side_effect = LuxPowerConnectionError("offline")
    mock_client.write_holding.reset_mock()

    try:
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always", RuntimeWarning)
            with pytest.raises(HomeAssistantError):
                await hub.holdings.async_write_holding(
                    HoldRegister.AC_CHARGE_POWER_CMD, 50
                )
            gc.collect()
    finally:
        await hub.async_shutdown()

    mock_client.write_holding.assert_not_called()
    assert not any(
        issubclass(w.category, RuntimeWarning) and "was never awaited" in str(w.message)
        for w in caught
    )


async def test_telemetry_mid_poll_push_keeps_entities_in_sync(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """In-flight telemetry poll keeps newer mid-poll push without duplicate notify."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    soc_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{TEST_SERIAL}_battery_soc"
    )
    assert soc_entity_id is not None
    soc_state = hass.states.get(soc_entity_id)
    assert soc_state is not None and soc_state.state == "29"

    notifications = 0

    def _on_telemetry() -> None:
        nonlocal notifications
        notifications += 1

    unsub = hub.telemetry.async_add_listener(_on_telemetry)
    poll_started = asyncio.Event()
    release_poll = asyncio.Event()

    async def _slow_poll() -> object:
        poll_started.set()
        await release_poll.wait()
        return build_input_data()

    refresh_task: asyncio.Task[None] | None = None
    try:
        mock_client.poll_inputs.side_effect = _slow_poll
        refresh_task = asyncio.create_task(hub.telemetry.async_refresh())
        await poll_started.wait()

        # Mid-poll push advances SOC to 42% while poll will still return 29%
        on_input = mock_client.init_kwargs["on_input_data"]
        on_input(replace(build_input_data(), soc=42))
        await hass.async_block_till_done()
        assert hub.telemetry.data.soc == 42
        soc_state = hass.states.get(soc_entity_id)
        assert soc_state is not None and soc_state.state == "42"
        count_after_push = notifications

        # Completing stale poll must not revert data or re-notify listeners
        release_poll.set()
        await refresh_task
        await hass.async_block_till_done()
        assert hub.telemetry.data.soc == 42
        soc_state = hass.states.get(soc_entity_id)
        assert soc_state is not None and soc_state.state == "42"
        assert notifications == count_after_push

        # A subsequent genuine push back to 29% must update both coordinator & entity
        on_input(build_input_data())
        await hass.async_block_till_done()
        assert hub.telemetry.data.soc == 29
        soc_state = hass.states.get(soc_entity_id)
        assert soc_state is not None and soc_state.state == "29"
        assert notifications == count_after_push + 1
    finally:
        release_poll.set()
        if refresh_task is not None and not refresh_task.done():
            await refresh_task
        unsub()
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()


async def test_holdings_mid_poll_push_keeps_entities_in_sync(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Holdings poll matching pre-poll state still notifies after mid-poll push."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    eps_entity_id = entity_registry.async_get_entity_id(
        "switch", DOMAIN, f"{TEST_SERIAL}_eps_mode"
    )
    assert eps_entity_id is not None
    eps_state = hass.states.get(eps_entity_id)
    assert eps_state is not None and eps_state.state == STATE_ON

    poll_started = asyncio.Event()
    release_poll = asyncio.Event()

    async def _slow_holdings_poll() -> HoldingState:
        poll_started.set()
        await release_poll.wait()
        return build_holding_state()

    refresh_task: asyncio.Task[None] | None = None
    try:
        mock_client.read_all_holdings.side_effect = _slow_holdings_poll
        refresh_task = asyncio.create_task(hub.holdings.async_refresh())
        await poll_started.wait()

        # Partial push toggles EPS off mid-poll
        on_holding = mock_client.init_kwargs["on_holding_update"]
        on_holding({int(HoldRegister.FUNC_ENABLE_1): 0})
        await hass.async_block_till_done()
        assert hub.holdings.data.get(int(HoldRegister.FUNC_ENABLE_1)) == 0
        eps_state = hass.states.get(eps_entity_id)
        assert eps_state is not None and eps_state.state == STATE_OFF

        # Poll finishes returning the pre-poll state (EPS on); entity must match
        release_poll.set()
        await refresh_task
        await hass.async_block_till_done()
        assert hub.holdings.data.get(int(HoldRegister.FUNC_ENABLE_1)) == (
            (1 << 0) | (1 << 15)
        )
        eps_state = hass.states.get(eps_entity_id)
        assert eps_state is not None and eps_state.state == STATE_ON
    finally:
        release_poll.set()
        if refresh_task is not None and not refresh_task.done():
            await refresh_task
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()


async def test_mid_poll_push_recovery_followed_by_poll_failure_notifies_unavailable(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Failed poll after mid-poll push recovery notifies entities as unavailable."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    soc_entity_id = entity_registry.async_get_entity_id(
        "sensor", DOMAIN, f"{TEST_SERIAL}_battery_soc"
    )
    assert soc_entity_id is not None

    # Start from unavailable state (previous_update_success = False)
    hub._handle_disconnect(None)
    await hass.async_block_till_done()
    assert hub.telemetry.last_update_success is False
    soc_state = hass.states.get(soc_entity_id)
    assert soc_state is not None and soc_state.state == STATE_UNAVAILABLE

    poll_started = asyncio.Event()
    release_poll = asyncio.Event()

    async def _failing_slow_poll() -> object:
        poll_started.set()
        await release_poll.wait()
        raise LuxPowerCommandError("rejected")

    refresh_task: asyncio.Task[None] | None = None
    try:
        mock_client.poll_inputs.side_effect = _failing_slow_poll
        refresh_task = asyncio.create_task(hub.telemetry.async_refresh())
        await poll_started.wait()

        # Mid-poll push temporarily restores availability
        on_input = mock_client.init_kwargs["on_input_data"]
        on_input(replace(build_input_data(), soc=42))
        await hass.async_block_till_done()
        assert hub.telemetry.last_update_success is True
        soc_state = hass.states.get(soc_entity_id)
        assert soc_state is not None and soc_state.state == "42"

        # Non-transport poll failure must still notify listeners back to unavailable
        release_poll.set()
        await refresh_task
        await hass.async_block_till_done()
        assert hub.telemetry.last_update_success is False
        soc_state = hass.states.get(soc_entity_id)
        assert soc_state is not None and soc_state.state == STATE_UNAVAILABLE
    finally:
        release_poll.set()
        if refresh_task is not None and not refresh_task.done():
            await refresh_task
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()


async def test_command_error_syncs_invalidated_holding_immediately(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Command error syncs invalidated cache immediately unless just reconnected."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    entity_id = entity_registry.async_get_entity_id(
        "number", DOMAIN, f"{TEST_SERIAL}_ac_charge_power_limit"
    )
    assert entity_id is not None
    state = hass.states.get(entity_id)
    assert state is not None and state.state == "100.0"

    try:
        # Simulate pyluxpower invalidating reg 66 on echo mismatch
        async def _mismatch_write(register: int, _value: int) -> int:
            mock_client.holdings.registers.pop(int(register), None)
            raise LuxPowerCommandError(
                "Failed to set holding register 66: got 99, expected 80"
            )

        mock_client.write_holding.side_effect = _mismatch_write
        with pytest.raises(HomeAssistantError):
            await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 80)
        await hass.async_block_till_done()

        assert hub.holdings.last_update_success is True
        assert hub.holdings.data.get(HoldRegister.AC_CHARGE_POWER_CMD) is None
        state = hass.states.get(entity_id)
        assert state is not None and state.state == STATE_UNKNOWN

        # Guard: command failure right after reconnect must not wipe cached holdings
        mock_client.connected = False

        async def _reconnect_and_clear() -> None:
            mock_client.connected = True
            mock_client.holdings = HoldingState()

        mock_client.connect.side_effect = _reconnect_and_clear
        with pytest.raises(HomeAssistantError):
            await hub.holdings.async_write_holding(
                HoldRegister.DISCHG_POWER_PERCENT_CMD, 50
            )
        assert hub.holdings.data.get(HoldRegister.DISCHG_POWER_PERCENT_CMD) == 80
    finally:
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()


async def test_write_and_holdings_timeout_schedule_single_reconnect(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Write and holdings timeouts schedule a single 10s reconnect timer."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=f"LXP 6K Hybrid ({TEST_SERIAL})",
        data={**TEST_CONFIG_DATA, "scan_interval": 3600},
        unique_id=TEST_SERIAL,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    hub = entry.runtime_data

    async def _connect() -> None:
        mock_client.connected = True

    try:
        # 1. Timeout during write schedules reconnect in 10s even with 3600s interval
        mock_client.write_holding.side_effect = LuxPowerTimeoutError("write timeout")
        with pytest.raises(HomeAssistantError):
            await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 80)
        await hass.async_block_till_done()

        assert mock_client.connected is False
        assert hub.telemetry.last_update_success is False
        assert hub.holdings.last_update_success is False
        first_unsub = hub._unsub_reconnect
        assert first_unsub is not None
        assert hub._reconnect_attempts == 1

        # Second failed write while offline keeps the same timer & backoff attempt
        mock_client.connect.side_effect = LuxPowerConnectionError("still down")
        with pytest.raises(HomeAssistantError):
            await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 80)
        assert hub._unsub_reconnect is first_unsub
        assert hub._reconnect_attempts == 1

        # Advance 10s -> reconnects and refreshes both coordinators
        mock_client.connect.side_effect = _connect
        mock_client.connect.reset_mock()
        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.reset_mock()
        mock_client.write_holding.side_effect = None

        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=10))
        await hass.async_block_till_done()

        assert mock_client.connect.await_count == 1
        assert mock_client.poll_inputs.await_count == 1
        assert mock_client.read_all_holdings.await_count == 1
        assert hub.telemetry.last_update_success is True
        assert hub.holdings.last_update_success is True
        assert hub._reconnect_attempts == 0
        assert hub._unsub_reconnect is None

        # 2. Timeout during holdings poll also schedules a 10s reconnect
        mock_client.connect.reset_mock()
        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.reset_mock()
        mock_client.read_all_holdings.side_effect = LuxPowerTimeoutError(
            "holdings timeout"
        )
        await hub.holdings.async_refresh()
        await hass.async_block_till_done()

        assert mock_client.connected is False
        assert hub.telemetry.last_update_success is False
        assert hub.holdings.last_update_success is False
        assert hub._unsub_reconnect is not None
        assert hub._reconnect_attempts == 1

        mock_client.read_all_holdings.side_effect = None
        async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=10))
        await hass.async_block_till_done()

        assert mock_client.connect.await_count == 1
        assert mock_client.poll_inputs.await_count == 1
        assert mock_client.read_all_holdings.await_count == 2
        assert hub.telemetry.last_update_success is True
        assert hub.holdings.last_update_success is True
        assert hub._reconnect_attempts == 0
        assert hub._unsub_reconnect is None
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_concurrent_reconnect_counts_and_refreshes_once(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """Concurrent callers entering async_ensure_connected reconnect only once."""
    hub = _create_hub(hass)
    hub._has_connected = True
    mock_client.connected = False
    mock_client.connect.reset_mock()

    connect_started = asyncio.Event()
    release_connect = asyncio.Event()

    async def _slow_connect() -> None:
        connect_started.set()
        await release_connect.wait()
        mock_client.connected = True

    mock_client.connect.side_effect = _slow_connect

    try:
        task_a = asyncio.create_task(hub.async_ensure_connected())
        task_b = asyncio.create_task(hub.async_ensure_connected())
        await connect_started.wait()
        await asyncio.sleep(0)

        release_connect.set()
        res_a, res_b = await asyncio.gather(task_a, task_b)

        assert mock_client.connect.await_count == 1
        assert hub.reconnect_count == 1
        assert sorted([res_a, res_b]) == [False, True]
    finally:
        release_connect.set()
        await hub.async_shutdown()


async def test_reconnect_followed_by_command_error_still_recovers_sibling(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Sibling sync remains pending when reconnect hits an app-level error."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    on_disconnect = mock_client.init_kwargs["on_disconnect"]
    on_input = mock_client.init_kwargs["on_input_data"]

    try:
        # 1. Telemetry reconnects, poll hits command error; next poll recovers both
        mock_client.connected = False
        on_disconnect(LuxPowerConnectionError("dropped"))
        await hass.async_block_till_done()

        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.reset_mock()
        mock_client.poll_inputs.side_effect = LuxPowerCommandError("bad input reply")
        await hub.telemetry.async_refresh()
        await hass.async_block_till_done()

        assert mock_client.connected is True
        assert hub.telemetry.last_update_success is False
        assert hub.holdings.last_update_success is False
        assert mock_client.read_all_holdings.await_count == 0

        mock_client.poll_inputs.side_effect = None
        await hub.telemetry.async_refresh()
        await hass.async_block_till_done()

        assert mock_client.read_all_holdings.await_count == 1
        assert hub.telemetry.last_update_success is True
        assert hub.holdings.last_update_success is True

        # 2. Push after reconnect command error triggers sibling once (no spam loop)
        mock_client.connected = False
        on_disconnect(LuxPowerConnectionError("dropped again"))
        await hass.async_block_till_done()

        mock_client.read_all_holdings.reset_mock()
        mock_client.poll_inputs.side_effect = LuxPowerCommandError("bad input reply")
        await hub.telemetry.async_refresh()
        await hass.async_block_till_done()

        mock_client.poll_inputs.side_effect = None
        mock_client.read_all_holdings.side_effect = LuxPowerCommandError(
            "persistent holdings error"
        )
        on_input(replace(build_input_data(), soc=40))
        await hass.async_block_till_done()
        assert hub.telemetry.last_update_success is True
        assert hub.holdings.last_update_success is False
        assert mock_client.read_all_holdings.await_count == 1

        on_input(replace(build_input_data(), soc=41))
        await hass.async_block_till_done()
        assert mock_client.read_all_holdings.await_count == 1

        # 3. Command reconnect failing with command error still syncs on next write
        mock_client.read_all_holdings.side_effect = None
        mock_client.connected = False
        on_disconnect(LuxPowerConnectionError("dropped third time"))
        await hass.async_block_till_done()

        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.reset_mock()

        async def _reconnect_empty_cache() -> None:
            mock_client.connected = True
            mock_client.holdings = HoldingState()

        mock_client.connect.side_effect = _reconnect_empty_cache
        mock_client.write_holding.side_effect = LuxPowerCommandError("rejected")
        with pytest.raises(HomeAssistantError):
            await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        assert hub.holdings.data.get(HoldRegister.AC_CHARGE_POWER_CMD) == 100
        assert mock_client.poll_inputs.await_count == 0
        assert mock_client.read_all_holdings.await_count == 0

        mock_client.write_holding.side_effect = None
        await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        await hass.async_block_till_done()

        assert mock_client.poll_inputs.await_count == 1
        assert mock_client.read_all_holdings.await_count == 1
        assert hub.telemetry.last_update_success is True
        assert hub.holdings.last_update_success is True
    finally:
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()


async def test_reconnect_backoff_works_without_telemetry_listeners(
    hass: HomeAssistant,
    entity_registry: er.EntityRegistry,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Hub reconnect backoff keeps retrying even with all telemetry sensors disabled."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    for reg_entry in er.async_entries_for_config_entry(
        entity_registry, mock_config_entry.entry_id
    ):
        if reg_entry.domain == "sensor":
            entity_registry.async_update_entity(
                reg_entry.entity_id,
                disabled_by=er.RegistryEntryDisabler.USER,
            )

    assert await hass.config_entries.async_reload(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    assert hub.telemetry.has_listeners is False
    assert hub.holdings.has_listeners is True

    on_disconnect = mock_client.init_kwargs["on_disconnect"]
    base_wall = dt_util.utcnow()
    base_loop_time = hass.loop.time()
    elapsed = 0.0

    async def _connect() -> None:
        mock_client.connected = True

    try:
        with (
            patch.object(
                hass.loop, "time", side_effect=lambda: base_loop_time + elapsed
            ),
            patch("time.time", side_effect=lambda: base_wall.timestamp() + elapsed),
        ):
            mock_client.connected = False
            mock_client.connect.reset_mock()
            mock_client.connect.side_effect = LuxPowerConnectionError("offline")
            on_disconnect(LuxPowerConnectionError("dropped"))
            await hass.async_block_till_done()

            assert hub._reconnect_attempts == 1
            assert hub.is_reconnect_scheduled is True

            # +10s: first retry via holdings fails and schedules 20s backoff
            elapsed = 10.0
            async_fire_time_changed(hass, base_wall + timedelta(seconds=elapsed))
            await hass.async_block_till_done()
            assert mock_client.connect.await_count == 1
            assert hub._reconnect_attempts == 2
            assert hub.is_reconnect_scheduled is True
            assert hub.next_reconnect_at is not None

            # +29s (+19s since attempt #1): still waiting on 20s backoff
            elapsed = 29.0
            async_fire_time_changed(hass, base_wall + timedelta(seconds=elapsed))
            await hass.async_block_till_done()
            assert mock_client.connect.await_count == 1

            # +30s (+20s since attempt #1): inverter back, both coordinators recover
            mock_client.connect.side_effect = _connect
            elapsed = 30.0
            async_fire_time_changed(hass, base_wall + timedelta(seconds=elapsed))
            await hass.async_block_till_done()
            assert mock_client.connect.await_count == 2
            assert hub.holdings.last_update_success is True
            assert hub.telemetry.last_update_success is True
            assert hub._reconnect_attempts == 0
            assert hub.is_reconnect_scheduled is False
            assert hub.next_reconnect_at is None
    finally:
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()


async def test_short_scan_interval_does_not_preempt_reconnect_backoff(
    hass: HomeAssistant,
    mock_client: MagicMock,
) -> None:
    """A 5s scan_interval never fires early during 10s/20s reconnect backoff."""
    entry = MockConfigEntry(
        domain=DOMAIN,
        title=f"LXP 6K Hybrid ({TEST_SERIAL})",
        data={**TEST_CONFIG_DATA, "scan_interval": 5},
        unique_id=TEST_SERIAL,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    hub = entry.runtime_data
    on_disconnect = mock_client.init_kwargs["on_disconnect"]
    base_wall = dt_util.utcnow()
    base_loop_time = hass.loop.time()
    elapsed = 0.0

    async def _connect() -> None:
        mock_client.connected = True

    try:
        with (
            patch.object(
                hass.loop, "time", side_effect=lambda: base_loop_time + elapsed
            ),
            patch("time.time", side_effect=lambda: base_wall.timestamp() + elapsed),
        ):
            hub.telemetry.async_set_updated_data(hub.telemetry.data)
            assert hub.telemetry._unsub_refresh is not None

            mock_client.connected = False
            mock_client.connect.reset_mock()
            mock_client.connect.side_effect = LuxPowerConnectionError("offline")
            on_disconnect(LuxPowerConnectionError("dropped"))
            await hass.async_block_till_done()

            assert hub.telemetry._unsub_refresh is None
            assert hub.is_reconnect_scheduled is True

            # Periodic 5s poll must stay suspended before the 10s reconnect timer
            for elapsed in (5.0, 9.0):
                async_fire_time_changed(hass, base_wall + timedelta(seconds=elapsed))
                await hass.async_block_till_done()
            assert mock_client.connect.await_count == 0

            # +10s: attempt #1 fails and schedules 20s backoff
            elapsed = 10.0
            async_fire_time_changed(hass, base_wall + timedelta(seconds=elapsed))
            await hass.async_block_till_done()
            assert mock_client.connect.await_count == 1
            assert hub._reconnect_attempts == 2
            assert hub.telemetry._unsub_refresh is None

            # Periodic 5s polls must stay suspended until +30s
            for elapsed in (15.0, 20.0, 25.0):
                async_fire_time_changed(hass, base_wall + timedelta(seconds=elapsed))
                await hass.async_block_till_done()
            assert mock_client.connect.await_count == 1

            # +30s: recovery resumes normal 5s fallback polling
            mock_client.connect.side_effect = _connect
            elapsed = 30.0
            async_fire_time_changed(hass, base_wall + timedelta(seconds=elapsed))
            await hass.async_block_till_done()
            assert mock_client.connect.await_count == 2
            assert hub.telemetry.last_update_success is True
            assert hub.holdings.last_update_success is True
            assert hub._reconnect_attempts == 0
            assert hub.is_reconnect_scheduled is False
            assert hub.telemetry._unsub_refresh is not None
    finally:
        await hass.config_entries.async_unload(entry.entry_id)
        await hass.async_block_till_done()


async def test_command_post_reconnect_refresh_transport_error_keeps_backoff(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Transport error in post-command holdings refresh never bypasses hub backoff."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    on_disconnect = mock_client.init_kwargs["on_disconnect"]

    try:
        mock_client.connected = False
        on_disconnect(LuxPowerConnectionError("dropped"))
        await hass.async_block_till_done()

        mock_client.poll_inputs.reset_mock()
        mock_client.read_all_holdings.side_effect = LuxPowerTimeoutError("sync timeout")
        await hub.holdings.async_write_holding(HoldRegister.AC_CHARGE_POWER_CMD, 50)
        await hass.async_block_till_done()

        assert mock_client.connected is False
        assert mock_client.poll_inputs.await_count == 0
        assert hub.is_reconnect_scheduled is True
        assert hub._reconnect_attempts == 1
        assert hub.holdings.last_update_success is False
        assert hub.telemetry.last_update_success is False
    finally:
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()


async def test_partial_recovery_does_not_reset_reconnect_backoff(
    hass: HomeAssistant,
    mock_config_entry: MockConfigEntry,
    mock_client: MagicMock,
) -> None:
    """Telemetry succeeding while holdings keeps timing out still scales backoff."""
    mock_config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(mock_config_entry.entry_id)
    await hass.async_block_till_done()

    hub = mock_config_entry.runtime_data
    on_disconnect = mock_client.init_kwargs["on_disconnect"]
    base_wall = dt_util.utcnow()
    base_loop_time = hass.loop.time()
    elapsed = 0.0

    try:
        with (
            patch.object(
                hass.loop, "time", side_effect=lambda: base_loop_time + elapsed
            ),
            patch("time.time", side_effect=lambda: base_wall.timestamp() + elapsed),
            patch(
                "custom_components.lxp_inverters.coordinator.dt_util.utcnow",
                side_effect=lambda: base_wall + timedelta(seconds=elapsed),
            ),
        ):
            mock_client.connected = False
            mock_client.read_all_holdings.side_effect = LuxPowerTimeoutError(
                "holdings timeout"
            )
            on_disconnect(LuxPowerConnectionError("dropped"))
            await hass.async_block_till_done()
            assert hub._reconnect_attempts == 1
            assert hub.next_reconnect_at == base_wall + timedelta(seconds=10)

            # +10s: telemetry succeeds, holdings times out -> 20s backoff
            elapsed = 10.0
            async_fire_time_changed(hass, base_wall + timedelta(seconds=elapsed))
            await hass.async_block_till_done()
            assert hub._reconnect_attempts == 2
            assert hub.next_reconnect_at == base_wall + timedelta(seconds=30)

            # +30s (+20s): telemetry succeeds, holdings times out -> 40s backoff
            elapsed = 30.0
            async_fire_time_changed(hass, base_wall + timedelta(seconds=elapsed))
            await hass.async_block_till_done()
            assert hub._reconnect_attempts == 3
            assert hub.next_reconnect_at == base_wall + timedelta(seconds=70)

            # +70s (+40s): holdings recovers too -> backoff resets completely
            mock_client.read_all_holdings.side_effect = None
            elapsed = 70.0
            async_fire_time_changed(hass, base_wall + timedelta(seconds=elapsed))
            await hass.async_block_till_done()
            assert hub.telemetry.last_update_success is True
            assert hub.holdings.last_update_success is True
            assert hub._reconnect_attempts == 0
            assert hub.is_reconnect_scheduled is False
            assert hub.next_reconnect_at is None
    finally:
        await hass.config_entries.async_unload(mock_config_entry.entry_id)
        await hass.async_block_till_done()
