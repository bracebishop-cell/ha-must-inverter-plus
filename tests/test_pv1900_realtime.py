"""PV1900 read-only live polling checks using a simulated Modbus client."""

import ast
import asyncio
import importlib.util
import logging
import sys
import types
import unittest
from pathlib import Path
from time import monotonic


ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "must_inverter_plus"


def load_mapper():
    package = types.ModuleType("pv_test_package")
    package.__path__ = []
    constants = types.ModuleType("pv_test_package.const")
    for name in ("INVERTER_ERROR", "INVERTER_WARNING", "CHARGER_ERROR", "CHARGER_WARNING"):
        setattr(constants, name, [None] * 64)
    sys.modules[package.__name__] = package
    sys.modules[constants.__name__] = constants
    spec = importlib.util.spec_from_file_location("pv_test_package.mapper", ROOT / "mapper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MAPPER = load_mapper()


def inverter_for(client):
    source = ast.parse((ROOT / "__init__.py").read_text())
    inverter = next(item for item in source.body if isinstance(item, ast.ClassDef) and item.name == "MustInverter")
    method = next(item for item in inverter.body if isinstance(item, ast.AsyncFunctionDef) and item.name == "_read_modbus_data")
    module = ast.fix_missing_locations(ast.Module(body=[method], type_ignores=[]))
    namespace = {name: getattr(MAPPER, name) for name in dir(MAPPER) if name.startswith("convert_")}
    namespace.update(asyncio=asyncio, monotonic=monotonic, MODEL_PH1100="ph1100", _LOGGER=logging.getLogger(__name__))
    exec(compile(module, str(ROOT / "__init__.py"), "exec"), namespace)

    class FakeInverter:
        _read_modbus_data = namespace["_read_modbus_data"]
        model = "pv1900"
        has_extra_registers = True

        def __init__(self):
            self._client = client
            self._lock = asyncio.Lock()
            self._device_id = 4
            self.data = {"InverterSerialNumber": 1}
            self.published = []

        async def _check_and_reopen(self):
            return True

        def _publish_updated_data(self, keys):
            self.published.extend(keys)

    return FakeInverter()


class FakeClient:
    def __init__(self, failed_address=None):
        self.requests = []
        self.failed_address = failed_address
        self.values = {15205: 1567, 15206: 527, 15207: 123, 15208: 550,
                       16205: 1375, 16207: 45, 16208: 610}

    async def read_holding_registers(self, *, address, count, device_id):
        self.requests.append((address, count))
        return types.SimpleNamespace(
            isError=lambda: address == self.failed_address,
            registers=[self.values.get(address + offset, 0) for offset in range(count)],
        )


class PV1900RealtimeTest(unittest.IsolatedAsyncioTestCase):
    async def test_fast_reads_publish_pv_and_battery_without_duplicate_pv1_request(self):
        client = FakeClient()
        inverter = inverter_for(client)

        success, updated, complete = await inverter._read_modbus_data(False)

        expected = {"PvVoltage": 1567, "BatteryVoltage": 527,
                    "ChargerCurrent": 123, "ChargerPower": 550,
                    "PV1ChargerCurrent": 123, "PV1ChargerPower": 550,
                    "PV2Voltage": 1375, "PV2ChargerCurrent": 45, "PV2ChargerPower": 610}
        self.assertTrue(success)
        self.assertTrue(complete)
        self.assertEqual({key: inverter.data[key] for key in expected}, expected)
        self.assertTrue(expected.keys() <= updated)
        self.assertTrue(expected.keys() <= set(inverter.published))
        self.assertEqual(client.requests.count((15205, 4)), 1)
        self.assertEqual(client.requests.count((16205, 4)), 1)
        self.assertNotIn((15207, 2), client.requests)

    async def test_failed_pv_block_keeps_previous_values_and_publishes_other_blocks(self):
        client = FakeClient(failed_address=16205)
        inverter = inverter_for(client)
        inverter.data.update(PV2Voltage=1111, PV2ChargerCurrent=22, PV2ChargerPower=333)

        success, updated, complete = await inverter._read_modbus_data(False)

        self.assertTrue(success)
        self.assertFalse(complete)
        self.assertEqual(inverter.data["PV2Voltage"], 1111)
        self.assertEqual(inverter.data["PV2ChargerCurrent"], 22)
        self.assertEqual(inverter.data["PV2ChargerPower"], 333)
        self.assertNotIn("PV2Voltage", updated)
        self.assertIn("BatteryVoltage", updated)
        self.assertIn("BatteryVoltage", inverter.published)

    async def test_pv2_success_does_not_republish_stale_pv1_after_pv1_failure(self):
        inverter = inverter_for(FakeClient(failed_address=15205))
        inverter.data.update(PV1ChargerCurrent=91, PV1ChargerPower=92)

        success, updated, complete = await inverter._read_modbus_data(False)

        self.assertTrue(success)
        self.assertFalse(complete)
        self.assertEqual(inverter.data["PV1ChargerCurrent"], 91)
        self.assertEqual(inverter.data["PV1ChargerPower"], 92)
        self.assertNotIn("PV1ChargerCurrent", updated)
        self.assertNotIn("PV1ChargerCurrent", inverter.published)
        self.assertIn("PV2Voltage", updated)
        self.assertIn("PV2Voltage", inverter.published)

    def test_converter_preserves_existing_signed_and_unsigned_aliases(self):
        result = MAPPER.convert_pv1900_realtime_charger({15205: 0xFFFF, 15206: 0x8000,
                                                        15207: 0xFFFF, 15208: 0x8000})
        self.assertEqual(result, {"PvVoltage": -1, "BatteryVoltage": -32768,
                                  "ChargerCurrent": -1, "ChargerPower": -32768,
                                  "PV1ChargerCurrent": 65535, "PV1ChargerPower": 32768})

    def test_pv2_voltage_sensor_register_and_scale(self):
        source = ast.parse((ROOT / "const.py").read_text())
        assignment = next(item for item in source.body if isinstance(item, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == "PV1900_SENSORS"
                                  for target in item.targets))
        sensor = next(item for item in assignment.value.elts
                      if isinstance(item.args[1], ast.Constant) and item.args[1].value == "PV2Voltage")
        self.assertEqual([ast.literal_eval(sensor.args[i]) for i in (0, 1, 2, 3, 6)],
                         [16205, "PV2Voltage", 0.1, "V", True])
        self.assertEqual(ast.unparse(sensor.args[4]), "Platform.SENSOR")
        self.assertEqual(ast.unparse(sensor.args[5]), "SensorDeviceClass.VOLTAGE")


if __name__ == "__main__":
    unittest.main()
