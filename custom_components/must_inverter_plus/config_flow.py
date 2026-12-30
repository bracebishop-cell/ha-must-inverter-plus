import logging
import voluptuous as vol

from collections.abc import Mapping

from typing import Any
from homeassistant.helpers.schema_config_entry_flow import SchemaConfigFlowHandler, SchemaFlowStep, SchemaFlowFormStep

from homeassistant.helpers.selector import selector, SelectSelectorMode
from homeassistant.const import (
    CONF_NAME,
    CONF_DEVICE,
    CONF_MODEL,
    CONF_SCAN_INTERVAL,
    CONF_MODE,
    CONF_HOST,
    CONF_PORT,
    CONF_TIMEOUT,
)

from .const import (
    DOMAIN,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_REALTIME_SCAN_INTERVAL,
    DEFAULT_DEVICE_ID,
    SUPPORTED_MODELS,
    CONF_BAUDRATE,
    CONF_PARITY,
    CONF_STOPBITS,
    CONF_BYTESIZE,
    CONF_RETRIES,
    CONF_RECONNECT_DELAY,
    CONF_RECONNECT_DELAY_MAX,
    CONF_DEVICE_ID,
    CONF_OVERLOAD_THRESHOLD,
    DEFAULT_OVERLOAD_THRESHOLD,
)

_LOGGER = logging.getLogger(__name__)


SERIAL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_DEVICE, default="/dev/ttyUSB0"): str,
        vol.Required(CONF_BAUDRATE, default=19200): int,
        vol.Required(CONF_PARITY, default="N"): str,
        vol.Required(CONF_STOPBITS, default=1): int,
        vol.Required(CONF_BYTESIZE, default=8): int,
    }
)

TCP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=502): int,
        vol.Required("bridge_cache_minutes", default=-1): vol.All(
            vol.Coerce(int), vol.Range(min=-1, max=60)
        ),
        vol.Required("tcp_profile", default="auto"): selector(
            {"select": {"options": ["auto", "bridge", "standard"],
                        "mode": SelectSelectorMode.DROPDOWN,
                        "translation_key": "tcp_profile"}}
        ),
    }
)

UDP_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Required(CONF_PORT, default=502): int,
    }
)

PUSH_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST, default="192.168.8.2"): vol.All(str, vol.Match(r"^([0-9]{1,3}\.){3}[0-9]{1,3}$")),
        vol.Required("push_port", default=1504): vol.All(vol.Coerce(int), vol.Range(min=1, max=65535)),
        vol.Required("bridge_key"): selector({"text": {"type": "password"}}),
    }
)

COMMON_SCHEMA = vol.Schema(
    {
        vol.Optional(CONF_NAME): str,
        vol.Required(CONF_OVERLOAD_THRESHOLD, default=DEFAULT_OVERLOAD_THRESHOLD): vol.All(
            vol.Coerce(float), vol.Range(min=1, max=100)
        ),
        vol.Required(CONF_MODE): selector(
            {
                "select": {
                    "mode": SelectSelectorMode.LIST,
                    "translation_key": CONF_MODE,
                    "options": ["push", "serial", "tcp", "udp"],
                }
            }
        ),
    }
)

MODBUS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_MODEL, default="autodetect"): selector(
            {
                "select": {
                    "mode": SelectSelectorMode.DROPDOWN,
                    "translation_key": CONF_MODEL,
                    "options": ["autodetect"] + SUPPORTED_MODELS,
                }
            }
        ),
        vol.Required(CONF_SCAN_INTERVAL, default=DEFAULT_SCAN_INTERVAL): vol.Coerce(float),
        vol.Required("realtime_scan_interval", default=DEFAULT_REALTIME_SCAN_INTERVAL): vol.All(
            vol.Coerce(float), vol.Range(min=1)
        ),
        vol.Required(CONF_TIMEOUT, default=2.0): vol.Coerce(float),
        vol.Required(CONF_RETRIES, default=3): int,
        vol.Required(CONF_RECONNECT_DELAY, default=0.3): vol.Coerce(float),
        vol.Required(CONF_RECONNECT_DELAY_MAX, default=1.0): vol.Coerce(float),
        vol.Required(CONF_DEVICE_ID, default=DEFAULT_DEVICE_ID): int,
    }
)


# needs to be async, probably a bug in HA
async def next_step(user_input):
    return user_input.get(CONF_MODE)


CONFIG_FLOW: Mapping[str, SchemaFlowStep] = {
    "user": SchemaFlowFormStep(next_step="common"),
    # Reconfigure is not yet supported by SchemaConfigFlowHandler as it creates a new entry instead of updating the existing one
    # "reconfigure": SchemaFlowFormStep(next_step="common"),
    "common": SchemaFlowFormStep(schema=COMMON_SCHEMA, next_step=next_step),
    "push": SchemaFlowFormStep(schema=PUSH_SCHEMA),
    "serial": SchemaFlowFormStep(schema=SERIAL_SCHEMA, next_step="modbus"),
    "tcp": SchemaFlowFormStep(schema=TCP_SCHEMA, next_step="modbus"),
    "udp": SchemaFlowFormStep(schema=UDP_SCHEMA, next_step="modbus"),
    "modbus": SchemaFlowFormStep(schema=MODBUS_SCHEMA),
}

OPTIONS_FLOW: Mapping[str, SchemaFlowStep] = {
    "init": SchemaFlowFormStep(next_step="common"),
    **CONFIG_FLOW,
}


class MustInverterConfigFlow(SchemaConfigFlowHandler, domain=DOMAIN):
    """Handle a config flow for MUST Inverter Plus."""

    config_flow = CONFIG_FLOW
    options_flow = OPTIONS_FLOW

    def async_config_entry_title(self, options: Mapping[str, Any]) -> str:
        """Return config entry title."""
        mode = options.get(CONF_MODE)

        if mode == "serial":
            return options.get(CONF_NAME) or options.get(CONF_DEVICE)
        else:
            return options.get(CONF_NAME) or options.get(CONF_HOST)
