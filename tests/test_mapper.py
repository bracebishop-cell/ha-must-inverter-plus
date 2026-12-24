"""Regression tests for the register converters used by the fast poll.

These tests intentionally avoid Home Assistant and physical Modbus hardware so
they can be run before copying the custom component to Home Assistant.
"""

from __future__ import annotations

import importlib.util
import sys
import types
import unittest
from pathlib import Path


def _load_mapper():
    """Load mapper.py with only the constants it needs."""
    root = Path(__file__).resolve().parents[1] / "custom_components" / "must_inverter_plus"
    package = types.ModuleType("must_inverter_plus")
    package.__path__ = []
    sys.modules["must_inverter_plus"] = package

    const = types.ModuleType("must_inverter_plus.const")
    const.INVERTER_ERROR = [None] * 64
    const.INVERTER_WARNING = [None] * 64
    const.CHARGER_ERROR = [None] * 64
    const.CHARGER_WARNING = [None] * 64
    sys.modules["must_inverter_plus.const"] = const

    spec = importlib.util.spec_from_file_location("must_inverter_plus.mapper", root / "mapper.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


MAPPER = _load_mapper()


class RealtimeMapperTest(unittest.TestCase):
    def test_base_realtime_converter_contains_overload_values(self):
        registers = {address: address - 25200 for address in range(25201, 25227)}

        converted = MAPPER.convert_realtime_partArr6(registers)

        self.assertEqual(converted["PLoad"], 15)
        self.assertEqual(converted["LoadPercent"], 16)
        self.assertEqual(converted["LoadCurrent"], 12)
        self.assertEqual(converted["GridFrequency"], 26)

    def test_base_realtime_converter_preserves_negative_power(self):
        registers = {address: 0 for address in range(25201, 25227)}
        registers[25215] = 0xFFFF

        self.assertEqual(MAPPER.convert_realtime_partArr6(registers)["PLoad"], -1)

    def test_battery_realtime_converter(self):
        converted = MAPPER.convert_realtime_battery({25273: 500, 25274: 0xFFFF})

        self.assertEqual(converted, {"BattPower": 500, "BattCurrent": -1})

    def test_ph1100_realtime_converter_excludes_cumulative_energy(self):
        registers = {address: 1 for address in range(25225, 25288)}

        converted = MAPPER.convert_ph1100_realtime(registers)

        self.assertEqual(converted["PLoad"], 1)
        self.assertEqual(converted["MainsPowerCT"], 1)
        self.assertNotIn("TotalLoadEnergy", converted)


if __name__ == "__main__":
    unittest.main()
