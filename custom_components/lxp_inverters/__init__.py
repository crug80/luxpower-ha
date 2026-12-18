"""The LuxPower Inverters integration."""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import HomeAssistant

from .const import (
    CONF_DATALOG,
    CONF_HEARTBEATS,
    CONF_MODEL,
    CONF_SERIAL,
    DEFAULT_HEARTBEATS,
    DEFAULT_MODEL,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    PLATFORMS,
)
from .coordinator import LuxPowerHub

type LuxPowerConfigEntry = ConfigEntry[LuxPowerHub]


async def async_setup_entry(hass: HomeAssistant, entry: LuxPowerConfigEntry) -> bool:
    """Set up LuxPower Inverters from a config entry."""
    heartbeats = bool(
        entry.options.get(
            CONF_HEARTBEATS, entry.data.get(CONF_HEARTBEATS, DEFAULT_HEARTBEATS)
        )
    )
    scan_interval = int(
        entry.options.get(
            CONF_SCAN_INTERVAL,
            entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
        )
    )

    hub = LuxPowerHub(
        hass,
        host=str(entry.data[CONF_HOST]),
        port=int(entry.data.get(CONF_PORT, DEFAULT_PORT)),
        datalog=str(entry.data[CONF_DATALOG]),
        serial=str(entry.data[CONF_SERIAL]),
        model_id=str(entry.data.get(CONF_MODEL, DEFAULT_MODEL)),
        heartbeats=heartbeats,
        scan_interval=scan_interval,
    )
    try:
        await hub.telemetry.async_config_entry_first_refresh()
        await hub.holdings.async_config_entry_first_refresh()
    except Exception:
        await hub.async_shutdown()
        raise

    entry.runtime_data = hub
    entry.async_on_unload(entry.add_update_listener(_async_update_listener))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: LuxPowerConfigEntry) -> bool:
    """Unload a LuxPower Inverters config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        await entry.runtime_data.async_shutdown()
    return unload_ok


async def _async_update_listener(
    hass: HomeAssistant, entry: LuxPowerConfigEntry
) -> None:
    """Reload integration when options are updated."""
    await hass.config_entries.async_reload(entry.entry_id)
