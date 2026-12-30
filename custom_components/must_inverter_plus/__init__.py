import asyncio
from homeassistant.helpers.storage import Store
from homeassistant.helpers import device_registry as dr
from .identity import BridgeIdentity, KEYS as IDENTITY_KEYS
import logging
import contextlib
from time import monotonic

from datetime import datetime, timedelta, timezone

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from pymodbus.client import AsyncModbusSerialClient, AsyncModbusTcpClient, AsyncModbusUdpClient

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

from .communication import Communication
from .const import (
    DOMAIN,
    CONF_BAUDRATE,
    CONF_PARITY,
    CONF_STOPBITS,
    CONF_BYTESIZE,
    CONF_RETRIES,
    CONF_RECONNECT_DELAY,
    CONF_RECONNECT_DELAY_MAX,
    CONF_DEVICE_ID,
    CONF_OVERLOAD_THRESHOLD,
    DEFAULT_SCAN_INTERVAL,
    DEFAULT_REALTIME_SCAN_INTERVAL,
    DEFAULT_OVERLOAD_THRESHOLD,
    DEFAULT_DEVICE_ID,
    get_sensors_for_model,
    MODEL_PV1900,
    MODEL_PH1100,
)

from .mapper import (
    convert_ph1100_partArr1,
    convert_ph1100_partArr2,
    convert_ph1100_partArr3,
    convert_ph1100_partArr4,
    convert_ph1100_realtime,
    convert_partArr2,
    convert_partArr3,
    convert_partArr4,
    convert_bridge_identity,
    convert_partArr5,
    convert_partArr6,
    convert_realtime_partArr6,
    convert_realtime_battery,
    convert_pv1900_realtime_charger,
    convert_pv1900_realtime_pv2,
    convert_battery_status,
    convert_pv_data,
)
# from .utils.register_monitor import RegisterMonitor

PLATFORMS = [
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.NUMBER,
    Platform.SELECT,
    Platform.SWITCH,
    Platform.BUTTON,
    Platform.TIME,
]
_LOGGER = logging.getLogger(__name__)

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


def _bridge(entry):
    """Select the PV1900 bridge without changing serial or UDP connections."""
    options = entry.options
    if options.get(CONF_MODE) == "push":
        return True
    if options.get(CONF_MODE) != "tcp":
        return False
    profile = options.get("tcp_profile", "auto")
    if profile != "auto":
        return profile == "bridge"
    return str(options.get(CONF_PORT)) == "1502" and options.get(
        CONF_MODEL, "autodetect"
    ) in (MODEL_PV1900, "autodetect", None)


def _platforms(entry):
    return [Platform.SENSOR, Platform.BINARY_SENSOR] if _bridge(entry) else PLATFORMS


async def async_setup(hass, config):
    hass.data[DOMAIN] = {}
    return True  # Return boolean to indicate that initialization was successful.


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up the MUST Inverter Plus component."""
    inverter = None

    try:
        entry.async_on_unload(entry.add_update_listener(async_reload_entry))

        # Initialize inverter with model-specific sensors
        inverter = MustInverter(hass, entry)

        if inverter._bridge_mode:
            options = entry.options
            inverter.identity = BridgeIdentity(
                Store(hass, 1, f"{DOMAIN}.identity.{entry.entry_id}"),
                [str(options[CONF_HOST]), int(options["push_port"] if inverter._push else options[CONF_PORT]), int(inverter._device_id)],
            )
            devices = dr.async_entries_for_config_entry(dr.async_get(hass), entry.entry_id)
            serials = [serial for dev in devices for domain, serial in dev.identifiers if domain == DOMAIN]
            try:
                inverter.data.update(await inverter.identity.restore(serials))
            except ValueError as exc:
                raise ConfigEntryNotReady(str(exc)) from exc

        if inverter._push:
            successReading = await inverter.start_push()
        else:
            successConnecting = await inverter.connect()

            if not successConnecting:
                raise ConfigEntryNotReady("Unable to connect to modbus device")

            successReading = await inverter._async_refresh_modbus_data()

        if inverter._bridge_mode and inverter.identity.conflict:
            raise ConfigEntryNotReady("Different serial number. Check the inverter before using this entry")
        if not successReading:
            raise ConfigEntryNotReady("Unable to read from modbus device")

        model = inverter.model
        sensors = get_sensors_for_model(model)
        if inverter._bridge_mode:
            sensors = [
                item for item in sensors
                if not (10101 <= item.address <= 10124
                        or 20006 <= item.address <= 20214)
            ]
        _LOGGER.debug("Setting up MUST Inverter Plus with model: %s", model)

        # Store sensors to be used by platforms
        hass.data[DOMAIN][entry.entry_id] = {"inverter": inverter, "sensors": sensors, "platforms": _platforms(entry)}

        await hass.config_entries.async_forward_entry_setups(entry, _platforms(entry))

        # Removing register monitor as we've found all needed registers
        # If you need to add it back, uncomment the following lines and set the ranges to scan in register_monitor.py
        # monitor = RegisterMonitor(hass)

        # Add monitoring to the update cycle, but at a slower rate
        # async def delayed_monitor():
        #     """Run monitor at a slower rate to avoid overwhelming the device."""
        #     try:
        #         while True:
        #             await monitor.scan_ranges(inverter)
        #             await asyncio.sleep(300)  # Run every 5 minutes
        #     except asyncio.CancelledError:
        #         _LOGGER.debug("Register monitor task cancelled")
        #         raise

        # monitor_task = asyncio.create_task(delayed_monitor())

        # Store the task so we can cancel it later
        # hass.data[DOMAIN][entry.entry_id]["monitor_task"] = monitor_task

        return True
    except ConfigEntryNotReady:
        # Release the serial port/socket, otherwise the next retry can't lock it
        if inverter is not None:
            inverter.close()
        raise
    except Exception as ex:
        _LOGGER.exception("Error setting up modbus device", exc_info=True)
        if inverter is not None:
            inverter.close()
        raise ConfigEntryNotReady("Unknown error connecting to modbus device") from ex


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, hass.data[DOMAIN][entry.entry_id]["platforms"])

    if unload_ok:
        # Cancel the monitor task
        if monitor_task := hass.data[DOMAIN][entry.entry_id].get("monitor_task"):
            monitor_task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await monitor_task

        inv = hass.data[DOMAIN][entry.entry_id]["inverter"]
        if inv._push:
            inv.close()
            if inv._stream:
                with contextlib.suppress(asyncio.CancelledError):
                    await inv._stream
        hass.data[DOMAIN].pop(entry.entry_id)

    return unload_ok


async def async_reload_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Update listener, called when the config entry options are changed."""
    await hass.config_entries.async_reload(entry.entry_id)


class MustInverter:
    def __init__(self, hass, entry: ConfigEntry):
        self._hass = hass
        self._callbacks = []
        self._entry = entry
        self._bridge_mode = _bridge(entry)
        self.health = Communication(_LOGGER)
        if self._bridge_mode:
            self.health.cache_seconds = 60 * int(entry.options.get("bridge_cache_minutes", -1))
        self.identity = None
        self._expiry_cancel = None
        # Check both data and options

        self._push = entry.options[CONF_MODE] == "push"
        self._stats = {}
        self._seen = {}
        self._stream = None
        if self._push:
            self.health.cache_seconds = -1
            self._client = None
        else:
            common = {
                "timeout": entry.options[CONF_TIMEOUT],
                "retries": entry.options[CONF_RETRIES],
                "reconnect_delay": entry.options[CONF_RECONNECT_DELAY],
                "reconnect_delay_max": entry.options[CONF_RECONNECT_DELAY_MAX],
            }

            match entry.options[CONF_MODE]:
                case "serial":
                    self._client = AsyncModbusSerialClient(
                        entry.options[CONF_DEVICE],
                        baudrate=entry.options[CONF_BAUDRATE],
                        stopbits=entry.options[CONF_STOPBITS],
                        bytesize=entry.options[CONF_BYTESIZE],
                        parity=entry.options[CONF_PARITY],
                        **common,
                    )
                case "tcp":
                    self._client = AsyncModbusTcpClient(entry.options[CONF_HOST], port=entry.options[CONF_PORT], **common)
                case "udp":
                    self._client = AsyncModbusUdpClient(entry.options[CONF_HOST], port=entry.options[CONF_PORT], **common)
                case _:
                    raise Exception("Invalid mode")

            self._client.rts = False
            self._client.dtr = False
        self._lock = asyncio.Lock()
        self._device_id = entry.options.get(CONF_DEVICE_ID, DEFAULT_DEVICE_ID)
        self._scan_interval = timedelta(seconds=entry.options.get(CONF_SCAN_INTERVAL, DEFAULT_SCAN_INTERVAL))
        self._realtime_scan_interval = timedelta(
            seconds=entry.options.get("realtime_scan_interval", DEFAULT_REALTIME_SCAN_INTERVAL)
        )
        self._poll_interval = min(self._scan_interval, self._realtime_scan_interval)
        self._last_full_refresh = float("-inf")
        self._reading = False
        self._overload_threshold = entry.options.get(CONF_OVERLOAD_THRESHOLD, DEFAULT_OVERLOAD_THRESHOLD)
        self._overload_active = False
        self._last_successful_poll = None
        self._last_successful_full_poll = None
        self._last_successful_load_poll = None
        self._last_poll_duration_ms = None
        self._consecutive_poll_failures = 0
        self._total_poll_failures = 0
        self._skipped_polls = 0
        self.registers = {}
        self.data = {}

    @callback
    def async_add_must_inverter_plus_sensor(self, update_callback, key=None):
        # This is the first sensor, set up interval.
        if not self._callbacks and not self._push:
            self._unsub_interval_method = async_track_time_interval(
                self._hass, self._async_refresh_modbus_data, self._poll_interval
            )

            if self._bridge_mode:
                self._expiry_cancel = async_track_time_interval(
                    self._hass, self._expire_readings, timedelta(seconds=1)
                )
        self._callbacks.append((update_callback, key))

    @callback
    def _expire_readings(self, now=None):
        changed = set(self.health.changed())
        if changed:
            for fn, key in tuple(self._callbacks):
                if key in changed or key is None:
                    try:
                        fn()
                    except Exception:
                        _LOGGER.exception("Cannot update freshness for %s", key)

    def is_fresh(self, key):
        if self.identity:
            if self.identity.conflict:
                return False
            if key in IDENTITY_KEYS:
                return key in self.data
        return key in self.data and (not self._bridge_mode or self.health.state(key) == "fresh")


    @callback
    def async_remove_must_inverter_plus_sensor(self, update_callback):
        self._callbacks[:] = [callback for callback in self._callbacks if callback[0] != update_callback]

        if not self._callbacks and not self._push:
            """stop the interval timer upon removal of last sensor"""
            self._unsub_interval_method()
            self._unsub_interval_method = None
            self.close()

    async def _async_refresh_modbus_data(self, now=None):
        started = monotonic()
        health = getattr(self, "health", None)
        if health and (started < health.retry_at or self._reading):
            self._skipped_polls += 1
            return False
        update_result = complete = False
        updated = set()
        try:
            if not await self._check_and_reopen():
                health.fail("connection", "disconnected")
                self._record_poll_failure()
                return False

            full_refresh = monotonic() - self._last_full_refresh >= self._scan_interval.total_seconds()
            update_result, updated, complete = await self.read_modbus_data(full_refresh)

            if complete:
                now_utc = datetime.now(timezone.utc)
                self._last_successful_poll = now_utc
                if full_refresh:
                    self._last_successful_full_poll = now_utc
                self._consecutive_poll_failures = 0
            else:
                self._record_poll_failure()

        except Exception as exc:
            health.fail("connection", type(exc).__name__)
            self._record_poll_failure()
            update_result = False
        finally:
            if health:
                health.finish(complete, bool(updated.difference(IDENTITY_KEYS)) if getattr(self, "identity", None) else bool(updated))
                if self._bridge_mode:
                    self._expire_readings()
            self._last_poll_duration_ms = round((monotonic() - started) * 1000, 1)
            for update_callback, key in self._callbacks:
                if key is None:
                    try:
                        update_callback()
                    except Exception:
                        _LOGGER.exception("error updating polling diagnostic entity")

        return update_result

    def _record_poll_failure(self):
        self._consecutive_poll_failures += 1
        self._total_poll_failures += 1

    def _publish_updated_data(self, updated_keys):
        """Publish a successful block before the next Modbus request begins."""
        # Entities require an identity and are not set up until the first read
        # has identified the inverter. Do not fire overload events from an
        # incomplete first read that will be discarded and retried.
        if "InverterSerialNumber" not in self.data:
            return

        if "LoadPercent" in updated_keys and (not getattr(self, "_push", False) or self.is_fresh("LoadPercent")):
            self._last_successful_load_poll = self.health.receipts["LoadPercent"][2] if getattr(self, "_push", False) else datetime.now(timezone.utc)
            try:
                self._handle_overload_state()
            except Exception:
                _LOGGER.exception("error processing inverter overload state")

        for update_callback, key in tuple(self._callbacks):
            if key is not None and key in updated_keys:
                try:
                    update_callback()
                except Exception:
                    _LOGGER.exception("error updating inverter entity %s", key)

    def _handle_overload_state(self):
        load_percent = self.data.get("LoadPercent")
        if load_percent is None:
            return

        overload = load_percent >= self._overload_threshold
        if overload and not self._overload_active:
            event_data = {
                "entry_id": self._entry.entry_id,
                "load_percent": load_percent,
                "load_power": self.data.get("PLoad"),
                "threshold": self._overload_threshold,
            }
            _LOGGER.warning("inverter overload threshold reached: %s", event_data)
            self._hass.bus.async_fire(f"{DOMAIN}_overload_detected", event_data)
        elif not overload and self._overload_active:
            _LOGGER.info("inverter overload threshold cleared at %s%%", load_percent)

        self._overload_active = overload

    @property
    def overload_active(self):
        return self._overload_active

    @property
    def overload_threshold(self):
        return self._overload_threshold

    @property
    def poll_health(self):
        return {
            **self.health.diagnostics(),
            **getattr(self, "_stats", {}),
            "last_successful_poll": self._last_successful_poll,
            "last_successful_full_poll": self._last_successful_full_poll,
            "last_successful_load_poll": self._last_successful_load_poll,
            "last_poll_duration": self._last_poll_duration_ms,
            "consecutive_poll_failures": self._consecutive_poll_failures,
            "total_poll_failures": self._total_poll_failures,
            "skipped_polls": self._skipped_polls,
        }

    @property
    def name(self):
        # Prefix the default device name so entity IDs stay distinct from the
        # upstream integration when both talk to the same inverter.
        return self._entry.options.get(
            CONF_NAME, f"MUST Inverter Plus {self.data.get('InverterMachineType', self.model)}"
        )

    @property
    def model(self):
        if self._bridge_mode:
            return MODEL_PV1900
        from_config = self._entry.options.get(CONF_MODEL)
        detected = self.data.get("InverterMachineType")

        if from_config == "autodetect":
            return detected

        return from_config or detected

    @property
    def has_extra_registers(self):
        return self.model == MODEL_PV1900

    def close(self):
        _LOGGER.info("closing modbus client")
        if self._expiry_cancel:
            self._expiry_cancel()
            self._expiry_cancel = None
        if self._push:
            if self._stream:
                self._stream.cancel()
            return
        self._client.close()

    async def start_push(self):
        ready = asyncio.Event()
        self._stream = self._entry.async_create_background_task(
            self._hass, self._listen(ready), "MUST Bridge updates"
        )
        try:
            await asyncio.wait_for(ready.wait(), 18)
        except asyncio.TimeoutError as exc:
            raise ConfigEntryNotReady(
                "Waiting for authenticated MUST Bridge and inverter identity. Check host, port, key and USB."
            ) from exc
        return True

    async def _listen(self, ready):
        from homeassistant.helpers.aiohttp_client import async_get_clientsession
        from .push import snapshots

        opts = self._entry.options
        delay = 1
        while True:
            try:
                async for frame in snapshots(
                    async_get_clientsession(self._hass), opts[CONF_HOST],
                    opts["push_port"], opts["bridge_key"].strip()
                ):
                    delay = 1
                    await self._snapshot(frame)
                    if "InverterSerialNumber" in self.data and not self.identity.conflict:
                        ready.set()
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                self._freeze("offline")
                self.health.last_error = f"Bridge connection lost ({type(exc).__name__})"
                if delay == 1:
                    _LOGGER.warning("MUST Bridge disconnected (%s), retrying", type(exc).__name__)
            await asyncio.sleep(delay)
            delay = min(30, delay * 2)

    def _diagnostic_update(self):
        for fn, key in tuple(self._callbacks):
            if key is None:
                try:
                    fn()
                except Exception:
                    _LOGGER.exception("Bridge status update failed")

    def _freeze(self, status):
        self._stats["communication"] = status
        for receipt in self.health.receipts.values():
            receipt[1] = 0
        self._expire_readings()
        self._diagnostic_update()

    async def _snapshot(self, frame):
        ok, total = frame["recent_ok"], frame["recent"]
        self._last_poll_duration_ms = frame["attempt_ms"]
        self._consecutive_poll_failures = frame["misses"]
        self._total_poll_failures = frame["failed"]
        self._stats = {
            "read_success": round(100 * ok / total, 1) if total else None,
            "failed_reads": frame["failed"],
            "sample_count": total,
        }
        changed = set()
        if frame["blocked"]:
            self.identity.conflict = True
            self.identity.status = "Bridge reports a different inverter"
        elif frame["id"] is not None:
            identity = convert_bridge_identity(dict(enumerate(frame["id"], 20000)))
            if await self.identity.accept(identity, self.data.get("InverterSerialNumber")):
                if any(self.data.get(k) != v for k, v in identity.items()):
                    changed.update(identity)
                self.data.update(identity)
        if self.identity.conflict:
            self.data = {k: v for k, v in self.data.items() if k in IDENTITY_KEYS}
            self._seen.clear()
            self.health.receipts.clear()
            self.health.states.clear()
            self._stats["communication"] = "offline"
            for fn, _ in tuple(self._callbacks):
                fn()
            return
        if frame["paused"] or "InverterSerialNumber" not in self.data:
            self._freeze("waiting")
            return
        self.health.last_error = None
        converters = {25201: convert_partArr6, 15201: convert_partArr3,
                      16205: convert_pv1900_realtime_pv2, 113: convert_battery_status}
        present = {b["a"] for b in frame["blocks"]}
        for key, source in self.health.sources.items():
            if source not in present and key in self.health.receipts:
                self.health.receipts[key][1] = 0
        live = 0
        for b in frame["blocks"]:
            addr, age = b["a"], b["age_ms"] / 1000
            sample = (frame["session"], b["ts"])
            ttl = b["ttl_ms"] / 1000
            live += age < ttl
            if self._seen.get(addr) == sample:
                continue
            regs = dict(enumerate(b["words"], addr))
            values = converters[addr](regs)
            if addr == 15201:
                values.update(convert_pv1900_realtime_charger(regs))
            stamp = datetime.fromisoformat(b["ts"].replace("Z", "+00:00"))
            self.health.acquired(addr, values, ttl, age, stamp)
            self.data.update(values)
            changed.update(values)
            self._seen[addr] = sample
            self._last_successful_poll = self.health.received
        self._stats["communication"] = "healthy" if live == 4 else "degraded" if live else "waiting"
        if changed:
            if live == 4:
                self._last_successful_full_poll = min(
                    receipt[2] for receipt in self.health.receipts.values()
                )
            self._publish_updated_data(changed)
        self._expire_readings()
        self._diagnostic_update()

    async def _check_and_reopen(self):
        if not self._client.connected:
            return await self.connect()

        return self._client.connected

    async def connect(self):
        async with self._lock:
            return await self._client.connect()

    async def write_modbus_data(self, address, value):
        if self._bridge_mode:
            return False
        if not await self._check_and_reopen():
            _LOGGER.error("not connected, refusing write to register %s", address)
            return False

        try:
            _LOGGER.debug("writing modbus data: %s %s", address, value)
            async with self._lock:
                response = await self._client.write_register(address=address, value=value, device_id=self._device_id)
        except Exception:
            _LOGGER.exception("error writing modbus data: %s %s", address, value)
            return False

        if response.isError():
            _LOGGER.error("error writing modbus data: %s", response)
            return False
        else:
            _LOGGER.debug("successfully wrote modbus data: %s %s", address, value)

        return True

    async def read_modbus_data(self, full_refresh=True):
        if self._reading:
            self._skipped_polls += 1
            return False, set(), False

        self._reading = True

        try:
            return await self._read_modbus_data(full_refresh)
        finally:
            # always clear the flag, even if the read is cancelled or raises
            self._reading = False

    async def _read_modbus_data(self, full_refresh):

        if self._bridge_mode:
            if full_refresh:
                registers_addresses = [
                    (20000, 20005, convert_bridge_identity),
                    (15201, 15221, convert_partArr3),
                    (25201, 25279, convert_partArr6),
                    (113, 114, convert_battery_status),
                    (15207, 15208, convert_pv_data),
                    (16205, 16208, convert_pv_data),
                ]
            else:
                registers_addresses = [
                    (25201, 25226, convert_realtime_partArr6),
                    (25273, 25274, convert_realtime_battery),
                    (15205, 15208, convert_pv1900_realtime_charger),
                    (16205, 16208, convert_pv1900_realtime_pv2),
                ]

        else:
            # Reading all the control messages at once (ranges 20016-20100 and/or
            # 10009-10100 are problematic) causes the inverter to shut down
            # immediately and the charger stops working afterwards (all registers
            # return zeroes). Requires the grid/batteries/PV to be disconnected and
            # the inverter restarted for it to come back online.
            if self.model == MODEL_PH1100:
                full_register_addresses = [
                    (10102, 10119, convert_ph1100_partArr1),  # Charger Control Messages
                    (15104, 15119, convert_ph1100_partArr2),  # Charger Display Messages
                    (20001, 20003, convert_ph1100_partArr3),  # Inverter Control Messages
                    (25225, 25339, convert_ph1100_partArr4),  # Inverter Display Messages
                ]
            else:
                # Base register ranges for all models
                full_register_addresses = [
                    # (10000, 10008, convert_partArr1), # Charger Control Messages
                    (10101, 10124, convert_partArr2),  # Charger Control Messages
                    (15201, 15221, convert_partArr3),  # Charger Display Messages
                    (20000, 20016, convert_partArr4),  # Inverter Control Messages
                    (20101, 20214, convert_partArr5),  # Inverter Control Messages
                    (25201, 25279, convert_partArr6),  # Inverter Display Messages
                ]

                # Add PV19-specific register ranges if needed
                # Keep register ranges for pv separate to not overload the inverter
                if self.has_extra_registers:
                    full_register_addresses.extend(
                        [
                            (113, 114, convert_battery_status),  # Battery Status (SoC, SoH)
                            (15207, 15208, convert_pv_data),  # PV1 Data (Current, Power)
                            (16205, 16208, convert_pv_data),  # PV2 Data (Voltage, Current, Power)
                        ]
                    )

            if full_refresh:
                registers_addresses = full_register_addresses
            elif self.model == MODEL_PH1100:
                # These display registers contain the values used for live energy-flow
                # dashboards. Configuration and cumulative energy values stay on the
                # slower full refresh.
                registers_addresses = [
                    (15104, 15119, convert_ph1100_partArr2),
                    (25225, 25287, convert_ph1100_realtime),
                ]
            else:
                # Read the power-flow blocks first, then the requested PV1900 solar
                # and charger-side battery values. Configuration and cumulative
                # values remain on the full refresh.
                registers_addresses = [
                    (25201, 25226, convert_realtime_partArr6),
                    (25273, 25274, convert_realtime_battery),
                ]
                if self.has_extra_registers:
                    registers_addresses.extend(
                        [
                            (15205, 15208, convert_pv1900_realtime_charger),
                            (16205, 16208, convert_pv1900_realtime_pv2),
                        ]
                    )

        read = {}
        updated_keys = set()
        complete = True

        health = getattr(self, "health", None)
        identity = getattr(self, "identity", None)
        if identity and not full_refresh:
            # Cache-only TCP check. No additional USB transaction.
            registers_addresses.insert(0, (20000, 20005, convert_bridge_identity))
        for register in registers_addresses:
            if identity and identity.conflict and register[0] != 20000:
                return False, set(), False
            start = register[0]
            converted = None
            if self.has_extra_registers:
                # PV1900 inverters are sensitive to back-to-back Modbus
                # requests. Preserve a short gap between every request,
                # including the standard ranges.
                await asyncio.sleep(0.1)

            end = register[1]
            count = end - start + 1

            try:
                block = f"{start}/{count}"

                if not await self._check_and_reopen():
                    complete = False
                    health.fail("connection", "disconnected")
                    break

                async with self._lock:
                    response = await self._client.read_holding_registers(
                        address=start, count=count, device_id=self._device_id
                    )
                if response.isError():
                    complete = False
                    if health:
                        health.fail(block, f"Modbus {getattr(response, 'exception_code', 'error')}")
                elif len(response.registers) != count:
                    complete = False
                    health.fail(block, "length mismatch")
                    ir.async_create_issue(
                        self._hass,
                        DOMAIN,
                        "mismatched_registers",
                        is_fixable=False,
                        severity=ir.IssueSeverity.ERROR,
                        translation_key="mismatched_registers",
                        is_persistent=False,
                        learn_more_url="https://github.com/mukaschultze/ha-must-inverter/issues/47",
                    )
                else:

                    for i in range(count):
                        read[start + i] = response.registers[i]
                    # Never refresh a different PV block from earlier loop iterations.
                    values = {start+i: v for i, v in enumerate(response.registers)} if self._bridge_mode else read
                    converted = register[2](values)
                    if identity and start == 20000:
                        if not await identity.accept(converted, self.data.get("InverterSerialNumber")):
                            self.data = {k: v for k, v in self.data.items() if k in IDENTITY_KEYS}
                            self.registers = {}
                            health.fail(block, "different inverter serial")
                            for fn, _ in tuple(self._callbacks):
                                try:
                                    fn()
                                except Exception:
                                    _LOGGER.exception("Unable to refresh unavailable entity")
                            return False, set(), False
                    if identity and start == 20000:
                        # A stored serial number must never make a dead USB connection look healthy.
                        if health:
                            health.pending.discard(block)
                    elif health:
                        ttl = float("inf") if start == 20000 else 8.5 if not full_refresh or start == 16205 else 35
                        health.success(block, converted, ttl)
                    self.data.update(converted)
                    updated_keys.update(converted)
            except asyncio.exceptions.CancelledError:
                _LOGGER.debug("cancelled modbus read")
                raise
            except Exception as exc:
                complete = False
                converted = None
                if health:
                    health.fail(block, type(exc).__name__)

            if converted is not None:
                self._publish_updated_data(converted.keys())


        if full_refresh:
            self.registers = read
            self._last_full_refresh = monotonic()
        # _LOGGER.debug("Data: %s", self.data)

        if identity and identity.conflict:
            return False, set(), False
        serial_number = self.data.get("InverterSerialNumber")

        if serial_number is None:
            # A verified identity is required before creating entities.

            return False, updated_keys, complete

        if serial_number == 0xFFFFFFFF or serial_number == 0:
            ir.async_create_issue(
                self._hass,
                DOMAIN,
                "no_serial_number",
                is_fixable=False,
                severity=ir.IssueSeverity.WARNING,
                translation_key="no_serial_number",
                data={"entry_id": self._entry.entry_id},
            )

        return True, updated_keys, complete

    def _device_info(self):
        return {
            "identifiers": {(DOMAIN, self.data["InverterSerialNumber"])},
            "name": self.name,
            "manufacturer": "Must Solar",
            "model": self.data.get("InverterMachineType", self.model),
            "hw_version": self.data.get("InverterHardwareVersion"),
            "sw_version": self.data.get("InverterSoftwareVersion"),
            "serial_number": str(self.data["InverterSerialNumber"]),
        }


async def async_remove_entry(hass: HomeAssistant, entry: ConfigEntry) -> None:
    """Discard this entry's identity when the user removes the integration."""
    await Store(hass, 1, f"{DOMAIN}.identity.{entry.entry_id}").async_remove()
