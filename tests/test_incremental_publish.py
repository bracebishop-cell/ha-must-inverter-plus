"""Exercise poll publication without a Home Assistant installation."""

import ast
import asyncio
import logging
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from time import monotonic


ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "must_inverter_plus"


def isolated_inverter():
    """Load the real polling and publishing methods, substituting only HA APIs."""
    source = ast.parse((ROOT / "__init__.py").read_text())
    inverter = next(node for node in source.body if isinstance(node, ast.ClassDef) and node.name == "MustInverter")
    names = {
        "_read_modbus_data", "_async_refresh_modbus_data", "_record_poll_failure",
        "_publish_updated_data", "_handle_overload_state",
    }
    methods = [node for node in inverter.body if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name in names]
    module = ast.fix_missing_locations(ast.Module(body=[ast.ClassDef(name="MustInverter", bases=[], keywords=[], body=methods, decorator_list=[])], type_ignores=[]))
    namespace = {
        "asyncio": asyncio, "datetime": datetime, "timedelta": timedelta,
        "timezone": timezone, "monotonic": monotonic, "DOMAIN": "must_inverter_plus",
        "MODEL_PH1100": "PH1100", "_LOGGER": logging.getLogger("test.incremental_publish"),
        "convert_realtime_partArr6": lambda values: {"PLoad": 4200, "LoadPercent": 95},
        "convert_realtime_battery": lambda values: {"PBatt": 1200},
        "convert_pv1900_realtime_charger": lambda values: {},
        "convert_pv1900_realtime_pv2": lambda values: {},
    }
    # Full-scan converter names are resolved when the method constructs its
    # register list, even though these tests run a fast poll.
    for name in (
        "convert_ph1100_partArr1", "convert_ph1100_partArr2", "convert_ph1100_partArr3",
        "convert_ph1100_partArr4", "convert_ph1100_realtime", "convert_partArr2",
        "convert_partArr3", "convert_partArr4", "convert_partArr5", "convert_partArr6",
        "convert_battery_status", "convert_pv_data",
    ):
        namespace[name] = lambda values: {}
    exec(compile(module, str(ROOT / "__init__.py"), "exec"), namespace)
    return namespace["MustInverter"]()


class FakeClient:
    def __init__(self):
        self.battery_started = asyncio.Event()
        self.release_battery = asyncio.Event()

    async def read_holding_registers(self, *, address, count, device_id):
        if address == 25273:
            self.battery_started.set()
            await self.release_battery.wait()
        return types.SimpleNamespace(isError=lambda: False, registers=[0] * count)


class IncrementalPublishTest(unittest.IsolatedAsyncioTestCase):
    def make_inverter(self):
        inverter = isolated_inverter()
        inverter._bridge_mode = False
        inverter.model = "PV1900"
        inverter.has_extra_registers = False
        inverter.data = {"InverterSerialNumber": 123}
        inverter._client = FakeClient()
        inverter._lock = asyncio.Lock()
        inverter._device_id = 1
        inverter._entry = types.SimpleNamespace(entry_id="test-entry")
        inverter.events = []
        inverter._hass = types.SimpleNamespace(bus=types.SimpleNamespace(async_fire=lambda *args: inverter.events.append(args)))
        inverter._overload_threshold = 90
        inverter._overload_active = False
        inverter._last_full_refresh = monotonic()
        inverter._scan_interval = timedelta(seconds=60)
        inverter._consecutive_poll_failures = 0
        inverter._total_poll_failures = 0
        inverter._last_successful_load_poll = None

        async def connected():
            return True

        inverter._check_and_reopen = connected
        inverter.read_modbus_data = inverter._read_modbus_data
        return inverter

    async def test_no_overload_event_before_inverter_identity(self):
        inverter = self.make_inverter()
        inverter.data = {"PLoad": 4200, "LoadPercent": 95}
        inverter._callbacks = []
        inverter._publish_updated_data({"PLoad", "LoadPercent"})
        self.assertEqual(inverter.events, [])
        self.assertFalse(inverter._overload_active)
        self.assertIsNone(inverter._last_successful_load_poll)

    async def test_load_and_overload_publish_before_next_request_finishes(self):
        inverter = self.make_inverter()
        updates = []
        inverter._callbacks = [
            (lambda: updates.append("load"), "PLoad"),
            (lambda: updates.append("overload"), "LoadPercent"),
            (lambda: updates.append("battery"), "PBatt"),
            (lambda: updates.append("diagnostics"), None),
        ]
        task = asyncio.create_task(inverter._async_refresh_modbus_data())
        try:
            await asyncio.wait_for(inverter._client.battery_started.wait(), 1)
            self.assertCountEqual(updates, ["load", "overload"])
            self.assertTrue(inverter._overload_active)
            self.assertIsNotNone(inverter._last_successful_load_poll)
            self.assertIsNotNone(inverter._last_successful_load_poll.tzinfo)
            self.assertEqual(inverter.events[0][0], "must_inverter_plus_overload_detected")
            self.assertEqual(inverter.events[0][1]["load_power"], 4200)
        finally:
            inverter._client.release_battery.set()
            await task
        self.assertCountEqual(updates, ["load", "overload", "battery", "diagnostics"])
        self.assertEqual(len(inverter.events), 1)

    async def test_bad_callback_does_not_break_poll_or_other_callbacks(self):
        inverter = self.make_inverter()
        updates = []

        def broken_callback():
            raise RuntimeError("callback failure")

        inverter._callbacks = [
            (broken_callback, "PLoad"),
            (lambda: updates.append("load"), "PLoad"),
            (lambda: updates.append("battery"), "PBatt"),
            (lambda: updates.append("diagnostics"), None),
        ]
        inverter._client.release_battery.set()
        with self.assertLogs("test.incremental_publish", level="ERROR") as captured:
            success = await inverter._async_refresh_modbus_data()
        self.assertTrue(success)
        self.assertCountEqual(updates, ["load", "battery", "diagnostics"])
        self.assertEqual(inverter._total_poll_failures, 0)
        self.assertFalse(any("error reading modbus data" in line.lower() for line in captured.output))


if __name__ == "__main__":
    unittest.main()
