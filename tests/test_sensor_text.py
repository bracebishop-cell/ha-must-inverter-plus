"""Sensor values and statistics metadata without a Home Assistant installation."""

import importlib.util
import sys
import types
import unittest
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "must_inverter_plus"
TEXT_KEYS = (
    "ChargerErrorMessage", "ChargerWarningMessage", "InverterErrorMessage",
    "InverterWarningMessage", "InverterMachineType", "InverterHardwareVersion",
    "InverterSoftwareVersion", "InverterSerialNumber",
)


def load_sensor_platform():
    """Import the real platform with just the HA interfaces it needs stubbed."""
    package = types.ModuleType("text_sensor_test")
    package.__path__ = [str(ROOT)]
    ha = types.ModuleType("homeassistant")
    components = types.ModuleType("homeassistant.components")
    ha_sensor = types.ModuleType("homeassistant.components.sensor")
    ha_const = types.ModuleType("homeassistant.const")
    ha_core = types.ModuleType("homeassistant.core")
    integration_const = types.ModuleType("text_sensor_test.const")
    integration_init = types.ModuleType("text_sensor_test.__init__")

    class FakeSensorEntity:
        _attr_state_class = None

        async def async_added_to_hass(self):
            self._remove_callbacks = []

        def async_on_remove(self, callback):
            self._remove_callbacks.append(callback)

    ha_sensor.SensorEntity = FakeSensorEntity
    ha_sensor.SensorDeviceClass = types.SimpleNamespace()
    ha_sensor.SensorStateClass = types.SimpleNamespace(
        MEASUREMENT="measurement", TOTAL_INCREASING="total_increasing"
    )
    ha_const.EntityCategory = types.SimpleNamespace(DIAGNOSTIC="diagnostic")
    ha_const.Platform = types.SimpleNamespace(SENSOR="sensor")
    ha_const.UnitOfEnergy = types.SimpleNamespace(KILO_WATT_HOUR="kWh")
    ha_const.UnitOfTime = types.SimpleNamespace(MILLISECONDS="ms")
    ha_core.callback = lambda function: function
    integration_const.DOMAIN = "must_inverter_plus"
    integration_const.OPTIONS = {"WorkState": ["poweron", "selftest", "offgrid"]}
    integration_const.Sensor = object
    integration_init.MustInverter = object

    modules = {
        "text_sensor_test": package,
        "text_sensor_test.const": integration_const,
        "text_sensor_test.__init__": integration_init,
        "homeassistant": ha,
        "homeassistant.components": components,
        "homeassistant.components.sensor": ha_sensor,
        "homeassistant.const": ha_const,
        "homeassistant.core": ha_core,
    }
    spec = importlib.util.spec_from_file_location("text_sensor_test.sensor", ROOT / "sensor.py")
    module = importlib.util.module_from_spec(spec)
    with patch.dict(sys.modules, modules):
        spec.loader.exec_module(module)
    return module


PLATFORM = load_sensor_platform()


def make_sensor(key, value, *, coeff=None, unit=None):
    inverter = types.SimpleNamespace(data={"InverterSerialNumber": 123, key: value})
    description = types.SimpleNamespace(
        name=key, coeff=coeff, unit=unit, device_class=None, enabled=True
    )
    return PLATFORM.MustInverterSensor(inverter, description)


class TextSensorTest(unittest.TestCase):
    def test_text_sensors_have_no_statistical_state_class_and_keep_text(self):
        values = ("No errors", "Overload, Low battery", "PV1900", "1.2.3", "")
        for key in TEXT_KEYS:
            for value in values:
                with self.subTest(key=key, value=value):
                    sensor = make_sensor(key, value)
                    self.assertIsNone(sensor._attr_state_class)
                    self.assertEqual(sensor.native_value, value)

    def test_text_value_is_not_scaled(self):
        sensor = make_sensor("InverterSoftwareVersion", "1.2.3", coeff=0.1)
        self.assertEqual(sensor.native_value, "1.2.3")

    def test_numeric_and_energy_sensors_keep_scaling_and_state_class(self):
        voltage = make_sensor("BatteryVoltage", 527, coeff=0.1, unit="V")
        self.assertAlmostEqual(voltage.native_value, 52.7)
        self.assertEqual(voltage._attr_state_class, "measurement")
        energy = make_sensor("AccumulatedLoadEnergy", 123, coeff=0.1, unit="kWh")
        self.assertAlmostEqual(energy.native_value, 12.3)
        self.assertEqual(energy._attr_state_class, "total_increasing")

    def test_enum_sensor_keeps_option_mapping_and_no_statistics(self):
        sensor = make_sensor("WorkState", 2)
        self.assertEqual(sensor.native_value, "offgrid")
        self.assertIsNone(sensor._attr_state_class)

    def test_missing_value_is_unavailable(self):
        sensor = make_sensor("ChargerErrorMessage", "No errors")
        del sensor._inverter.data["ChargerErrorMessage"]
        self.assertFalse(sensor.available)
        self.assertIsNone(sensor.native_value)


class SensorSubscriptionTest(unittest.IsolatedAsyncioTestCase):
    async def test_both_sensor_types_unregister_on_removal(self):
        for diagnostic in (False, True):
            with self.subTest(diagnostic=diagnostic):
                subscriptions = []
                inverter = types.SimpleNamespace(data={"InverterSerialNumber": 123})
                inverter.async_add_must_inverter_plus_sensor = lambda cb, key: subscriptions.append((cb, key))
                inverter.async_remove_must_inverter_plus_sensor = lambda cb: subscriptions.remove(
                    next(item for item in subscriptions if item[0] == cb)
                )
                if diagnostic:
                    sensor = PLATFORM.MustInverterDiagnosticSensor(
                        inverter, "last_successful_load_poll", "Last load", None, None
                    )
                else:
                    description = types.SimpleNamespace(
                        name="PLoad", coeff=None, unit="W", device_class=None, enabled=True
                    )
                    sensor = PLATFORM.MustInverterSensor(inverter, description)
                await sensor.async_added_to_hass()
                self.assertEqual(subscriptions[0][1], "LoadPercent" if diagnostic else "PLoad")
                self.assertEqual(len(sensor._remove_callbacks), 1)
                sensor._remove_callbacks[0]()
                self.assertEqual(subscriptions, [])


if __name__ == "__main__":
    unittest.main()
