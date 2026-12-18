"""Config flow for LuxPower Inverters."""

import logging
from typing import Any, override

import probatio
from pyluxpower import (
    INVERTER_MODELS,
    LuxPowerClient,
    LuxPowerConnectionError,
    LuxPowerError,
    LuxPowerProtocolError,
    LuxPowerTimeoutError,
    get_inverter_model,
    validate_serial,
)

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlowWithReload,
)
from homeassistant.const import CONF_HOST, CONF_PORT, CONF_SCAN_INTERVAL
from homeassistant.core import callback
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectOptionDict,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
)

from .const import (
    CONF_DATALOG,
    CONF_HEARTBEATS,
    CONF_MODEL,
    CONF_SERIAL,
    CONNECT_TIMEOUT,
    DEFAULT_HEARTBEATS,
    DEFAULT_MODEL,
    DEFAULT_PORT,
    DEFAULT_SCAN_INTERVAL,
    DOMAIN,
    MAX_SCAN_INTERVAL,
    MIN_SCAN_INTERVAL,
)

_LOGGER = logging.getLogger(__name__)


class _InvalidDatalogError(Exception):
    """Sentinel for invalid datalogger serial."""


class _InvalidSerialError(Exception):
    """Sentinel for invalid inverter serial."""


def _model_options() -> list[SelectOptionDict]:
    return [
        SelectOptionDict(value=model_id, label=model_cls.display_name)
        for model_id, model_cls in INVERTER_MODELS.items()
    ]


def _connection_schema_fields(defaults: dict[str, Any] | None = None) -> dict[Any, Any]:
    cfg = defaults or {}
    return {
        probatio.Required(CONF_HOST, default=cfg.get(CONF_HOST, "")): str,
        probatio.Required(
            CONF_PORT, default=cfg.get(CONF_PORT, DEFAULT_PORT)
        ): probatio.All(probatio.Coerce(int), probatio.Range(min=1, max=65535)),
        probatio.Required(CONF_DATALOG, default=cfg.get(CONF_DATALOG, "")): str,
        probatio.Required(CONF_SERIAL, default=cfg.get(CONF_SERIAL, "")): str,
        probatio.Required(
            CONF_MODEL, default=cfg.get(CONF_MODEL, DEFAULT_MODEL)
        ): SelectSelector(
            SelectSelectorConfig(
                options=_model_options(),
                mode=SelectSelectorMode.DROPDOWN,
            )
        ),
    }


def _build_reconfigure_schema(
    defaults: dict[str, Any] | None = None,
) -> probatio.Schema:
    return probatio.Schema(_connection_schema_fields(defaults))


def _build_user_schema(defaults: dict[str, Any] | None = None) -> probatio.Schema:
    cfg = defaults or {}
    return probatio.Schema(
        {
            **_connection_schema_fields(cfg),
            probatio.Required(
                CONF_HEARTBEATS, default=cfg.get(CONF_HEARTBEATS, DEFAULT_HEARTBEATS)
            ): bool,
            probatio.Required(
                CONF_SCAN_INTERVAL,
                default=cfg.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            ): NumberSelector(
                NumberSelectorConfig(
                    min=MIN_SCAN_INTERVAL,
                    max=MAX_SCAN_INTERVAL,
                    step=1,
                    mode=NumberSelectorMode.BOX,
                )
            ),
        }
    )


def _extract_connection_data(user_input: dict[str, Any]) -> dict[str, Any]:
    return {
        CONF_HOST: user_input[CONF_HOST],
        CONF_PORT: int(user_input[CONF_PORT]),
        CONF_DATALOG: user_input[CONF_DATALOG],
        CONF_SERIAL: user_input[CONF_SERIAL],
        CONF_MODEL: user_input[CONF_MODEL],
    }


async def _async_validate_connection(
    user_input: dict[str, Any], *, heartbeats: bool
) -> None:
    try:
        validate_serial(str(user_input[CONF_DATALOG]))
    except LuxPowerProtocolError as err:
        raise _InvalidDatalogError from err

    try:
        validate_serial(str(user_input[CONF_SERIAL]))
    except LuxPowerProtocolError as err:
        raise _InvalidSerialError from err

    client = LuxPowerClient(
        host=str(user_input[CONF_HOST]),
        port=int(user_input[CONF_PORT]),
        datalog=str(user_input[CONF_DATALOG]),
        serial=str(user_input[CONF_SERIAL]),
        model=str(user_input[CONF_MODEL]),
        heartbeats=heartbeats,
        connect_timeout=CONNECT_TIMEOUT,
        command_timeout=CONNECT_TIMEOUT,
        read_timeout=CONNECT_TIMEOUT,
    )
    try:
        await client.connect()
        await client.poll_inputs()
    finally:
        await client.disconnect()


class LuxPowerConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for LuxPower Inverters."""

    VERSION = 1

    @staticmethod
    @callback
    @override
    def async_get_options_flow(
        config_entry: ConfigEntry[Any],
    ) -> OptionsFlowWithReload:
        """Return the options flow handler."""
        return LuxPowerOptionsFlow()

    async def _async_try_validate(
        self, user_input: dict[str, Any], *, heartbeats: bool
    ) -> dict[str, str]:
        errors: dict[str, str] = {}
        try:
            await _async_validate_connection(user_input, heartbeats=heartbeats)
        except _InvalidDatalogError:
            errors[CONF_DATALOG] = "invalid_datalog"
        except _InvalidSerialError:
            errors[CONF_SERIAL] = "invalid_serial"
        except LuxPowerTimeoutError:
            errors["base"] = "timeout"
        except LuxPowerConnectionError, LuxPowerProtocolError, LuxPowerError:
            errors["base"] = "cannot_connect"
        except Exception:
            _LOGGER.exception("Unexpected exception during LuxPower connection check")
            errors["base"] = "unknown"
        return errors

    @override
    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            connection_data = _extract_connection_data(user_input)
            heartbeats = bool(user_input[CONF_HEARTBEATS])
            options = {
                CONF_HEARTBEATS: heartbeats,
                CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
            }
            errors = await self._async_try_validate(
                connection_data, heartbeats=heartbeats
            )
            if not errors:
                serial = str(connection_data[CONF_SERIAL])
                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_configured()
                model = get_inverter_model(str(connection_data[CONF_MODEL]))
                return self.async_create_entry(
                    title=f"{model.display_name} ({serial})",
                    data=connection_data,
                    options=options,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=_build_user_schema(user_input),
            errors=errors,
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        entry = self._get_reconfigure_entry()
        current_heartbeats = bool(
            entry.options.get(
                CONF_HEARTBEATS,
                entry.data.get(CONF_HEARTBEATS, DEFAULT_HEARTBEATS),
            )
        )
        errors: dict[str, str] = {}
        if user_input is not None:
            connection_data = _extract_connection_data(user_input)
            errors = await self._async_try_validate(
                connection_data, heartbeats=current_heartbeats
            )
            if not errors:
                serial = str(connection_data[CONF_SERIAL])
                await self.async_set_unique_id(serial)
                self._abort_if_unique_id_mismatch()
                model = get_inverter_model(str(connection_data[CONF_MODEL]))
                return self.async_update_reload_and_abort(
                    entry,
                    title=f"{model.display_name} ({serial})",
                    data_updates=connection_data,
                )

        return self.async_show_form(
            step_id="reconfigure",
            data_schema=_build_reconfigure_schema(user_input or dict(entry.data)),
            errors=errors,
        )


class LuxPowerOptionsFlow(OptionsFlowWithReload):
    """Handle options flow for LuxPower Inverters."""

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(
                title="",
                data={
                    CONF_HEARTBEATS: bool(user_input[CONF_HEARTBEATS]),
                    CONF_SCAN_INTERVAL: int(user_input[CONF_SCAN_INTERVAL]),
                },
            )

        current_heartbeats = bool(
            self.config_entry.options.get(
                CONF_HEARTBEATS,
                self.config_entry.data.get(CONF_HEARTBEATS, DEFAULT_HEARTBEATS),
            )
        )
        current_interval = int(
            self.config_entry.options.get(
                CONF_SCAN_INTERVAL,
                self.config_entry.data.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL),
            )
        )
        schema = probatio.Schema(
            {
                probatio.Required(CONF_HEARTBEATS, default=current_heartbeats): bool,
                probatio.Required(
                    CONF_SCAN_INTERVAL, default=current_interval
                ): NumberSelector(
                    NumberSelectorConfig(
                        min=MIN_SCAN_INTERVAL,
                        max=MAX_SCAN_INTERVAL,
                        step=1,
                        mode=NumberSelectorMode.BOX,
                    )
                ),
            }
        )
        return self.async_show_form(step_id="init", data_schema=schema)
