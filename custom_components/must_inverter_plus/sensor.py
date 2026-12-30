import logging
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorStateClass
from homeassistant.const import EntityCategory, Platform, UnitOfEnergy, UnitOfTime
from homeassistant.core import callback

from .const import DOMAIN, OPTIONS, Sensor
from .__init__ import MustInverter

_LOGGER = logging.getLogger(__name__)

# These values are text, not numeric measurements. A state class tells Home
# Assistant to interpret a sensor as a number and compile statistics for it.
TEXT_SENSOR_KEYS = frozenset(
    {
        "ChargerErrorMessage",
        "ChargerWarningMessage",
        "InverterErrorMessage",
        "InverterWarningMessage",
        "InverterMachineType",
        "InverterSerialNumber",
        "InverterHardwareVersion",
        "InverterSoftwareVersion",
    }
)


async def async_setup_entry(hass, entry, async_add_entities):
    inverter_data = hass.data[DOMAIN][entry.entry_id]
    inverter = inverter_data["inverter"]
    sensors = inverter_data["sensors"]
    entities = []

    for sensor_info in sensors:
        if sensor_info.platform == Platform.SENSOR:
            sensor = MustInverterSensor(inverter, sensor_info)
            entities.append(sensor)

    entities.extend(
        MustInverterDiagnosticSensor(inverter, key, name, device_class, unit)
        for key, name, device_class, unit in (
            ("read_success", "Read success last 100", None, "%"),
            ("failed_reads", "Failed reads", None, None),
            ("communication", "Communication status", None, None),
            ("last_received", "Last data received", SensorDeviceClass.TIMESTAMP, None),
            ("last_successful_poll", "Last successful poll", SensorDeviceClass.TIMESTAMP, None),
            ("last_successful_full_poll", "Last successful full poll", SensorDeviceClass.TIMESTAMP, None),
            ("last_successful_load_poll", "Last successful load reading", SensorDeviceClass.TIMESTAMP, None),
            ("last_poll_duration", "Last poll duration", SensorDeviceClass.DURATION, UnitOfTime.MILLISECONDS),
            ("consecutive_poll_failures", "Consecutive poll failures", None, None),
            ("total_poll_failures", "Total poll failures", None, None),
            ("skipped_polls", "Skipped polls", None, None),
        )
    )

    if inverter._bridge_mode:
        entities.append(LastReadings(inverter, entities.copy()))

    async_add_entities(entities)
    return True


class MustInverterSensor(SensorEntity):
    def __init__(self, inverter: MustInverter, sensor_info: Sensor):
        """Initialize the sensor."""
        self._inverter = inverter
        self._key = sensor_info.name
        self._coeff = sensor_info.coeff or 1

        self._attr_has_entity_name = True
        self._attr_unique_id = f"{DOMAIN}_{self._inverter.data['InverterSerialNumber']}_{self._key}"
        self._attr_translation_key = self._key.lower()
        self._attr_native_unit_of_measurement = sensor_info.unit
        self._attr_device_class = sensor_info.device_class
        self._attr_entity_registry_enabled_default = sensor_info.enabled
        self._attr_options = OPTIONS.get(self._key)

        if self._attr_native_unit_of_measurement == UnitOfEnergy.KILO_WATT_HOUR:
            self._attr_state_class = SensorStateClass.TOTAL_INCREASING
        elif self._attr_options is None and self._key not in TEXT_SENSOR_KEYS:
            self._attr_state_class = SensorStateClass.MEASUREMENT

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        self._inverter.async_add_must_inverter_plus_sensor(self._inverter_data_updated, self._key)
        self.async_on_remove(lambda: self._inverter.async_remove_must_inverter_plus_sensor(self._inverter_data_updated))

    @callback
    def _inverter_data_updated(self):
        self.async_write_ha_state()

    @property
    def native_value(self):
        if self._key in self._inverter.data:
            if self._attr_options is not None:
                return self._attr_options[self._inverter.data[self._key]]
            value = self._inverter.data[self._key]
            if isinstance(value, str):
                return value
            return value * self._coeff

    @property
    def device_info(self) -> dict[str, Any] | None:
        return self._inverter._device_info()

    @property
    def extra_state_attributes(self):
        if self._inverter._bridge_mode:
            if self._inverter.identity and self._key in ("InverterSerialNumber", "InverterMachineType", "InverterHardwareVersion", "InverterSoftwareVersion"):
                return {"identity_source": self._inverter.identity.status}
            attrs = self._inverter.health.details(self._key, self.native_value)
            attrs["cached"] = self._using_cache()
            if self._key in TEXT_SENSOR_KEYS or self._attr_options is not None:
                attrs.pop("cache_expires_utc", None)
            return attrs
        return None

    def _using_cache(self):
        inv = self._inverter
        return (
            inv._bridge_mode
            and not (inv.identity and inv.identity.conflict)
            and self._key not in TEXT_SENSOR_KEYS
            and self._attr_options is None
            and isinstance(inv.data.get(self._key), (int, float))
            and not isinstance(inv.data[self._key], bool)
            and inv.health.can_display(self._key)
        )

    @property
    def available(self) -> bool:
        return self._key in self._inverter.data and (
            self._inverter.is_fresh(self._key) or self._using_cache()
        )


class MustInverterDiagnosticSensor(SensorEntity):
    """Expose polling health without performing additional Modbus requests."""

    _attr_has_entity_name = True
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(self, inverter: MustInverter, key: str, name: str, device_class, unit: str | None):
        self._inverter = inverter
        self._key = key
        self._attr_name = name
        self._attr_unique_id = f"{DOMAIN}_{self._inverter.data['InverterSerialNumber']}_diagnostic_{key}"
        self._attr_device_class = device_class
        self._attr_native_unit_of_measurement = unit
        # These are useful while troubleshooting, but timestamp and duration
        # values change every fast poll. Keep them out of Recorder by default.
        self._attr_entity_registry_enabled_default = key in {"read_success", "failed_reads", "communication", "last_received"}

        if key == "last_poll_duration":
            self._attr_state_class = SensorStateClass.MEASUREMENT

    async def async_added_to_hass(self):
        await super().async_added_to_hass()
        # The load timestamp is updated as soon as that block is read; the
        # other diagnostics change when a poll finishes or fails.
        key = "LoadPercent" if self._key == "last_successful_load_poll" else None
        self._inverter.async_add_must_inverter_plus_sensor(self._inverter_data_updated, key)
        self.async_on_remove(lambda: self._inverter.async_remove_must_inverter_plus_sensor(self._inverter_data_updated))

    @callback
    def _inverter_data_updated(self):
        self.async_write_ha_state()

    @property
    def extra_state_attributes(self):
        if self._key == "communication":
            health = self._inverter.health
            return {"last_error": health.last_error, "pending_blocks": sorted(health.pending),
                    "empty_polls": health.empty, "sample_count": self._inverter.poll_health.get("sample_count", len(health.results))}
        return None

    @property
    def native_value(self):
        return self._inverter.poll_health[self._key]

    @property
    def device_info(self) -> dict[str, Any] | None:
        return self._inverter._device_info()

class LastReadings(MustInverterDiagnosticSensor):
    """Keep historical readings accessible even when HA drops unavailable attributes."""

    def __init__(self, inverter, sensors):
        super().__init__(inverter, "last_readings", "Delayed readings", None, None)
        self._attr_entity_registry_enabled_default = True
        self._sensors = [s for s in sensors if isinstance(s, MustInverterSensor)]

    @property
    def native_value(self):
        return len(self.extra_state_attributes)

    @property
    def extra_state_attributes(self):
        result = {}
        for sensor in self._sensors:
            key = sensor._key
            if self._inverter.health.state(key) not in ("delayed", "stale"):
                continue
            try:
                attrs = sensor.extra_state_attributes
            except (IndexError, KeyError, TypeError):
                continue
            result[key] = {**attrs, "unit": sensor._attr_native_unit_of_measurement}
        return result
