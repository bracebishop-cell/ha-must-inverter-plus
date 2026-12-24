"""Regression test for the integration's time-platform name collision."""

import ast
import importlib
import logging
import sys
import types
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "must_inverter_plus"


def make_isolated_package():
    """Load the real poll method and clock import without Home Assistant."""
    source = ast.parse((ROOT / "__init__.py").read_text())
    clock_imports = [
        node for node in source.body
        if (isinstance(node, ast.Import) and any(alias.name == "time" for alias in node.names))
        or (isinstance(node, ast.ImportFrom) and node.module == "time")
    ]
    inverter = next(node for node in source.body if isinstance(node, ast.ClassDef) and node.name == "MustInverter")
    methods = [node for node in inverter.body if isinstance(node, ast.AsyncFunctionDef) and node.name == "_async_refresh_modbus_data"]
    methods += [node for node in inverter.body if isinstance(node, ast.FunctionDef) and node.name == "_record_poll_failure"]
    isolated_class = ast.ClassDef(name="MustInverter", bases=[], keywords=[], body=methods, decorator_list=[])
    module = ast.fix_missing_locations(ast.Module(body=[*clock_imports, isolated_class], type_ignores=[]))

    package = types.ModuleType("poll_clock_test_package")
    package.__path__ = [str(ROOT)]
    package.__package__ = package.__name__
    package.__dict__.update(datetime=datetime, timedelta=timedelta, timezone=timezone, _LOGGER=logging.getLogger(__name__))
    exec(compile(module, str(ROOT / "__init__.py"), "exec"), package.__dict__)
    return package


class PollClockTest(unittest.IsolatedAsyncioTestCase):
    async def test_poll_after_loading_time_platform(self):
        package = make_isolated_package()
        ha = types.ModuleType("homeassistant")
        components = types.ModuleType("homeassistant.components")
        ha_time = types.ModuleType("homeassistant.components.time")
        ha_time.TimeEntity = type("TimeEntity", (), {})
        core = types.ModuleType("homeassistant.core")
        core.callback = lambda func: func
        ha_const = types.ModuleType("homeassistant.const")
        ha_const.Platform = types.SimpleNamespace(TIME="time")
        integration_const = types.ModuleType(f"{package.__name__}.const")
        integration_const.DOMAIN = "must_inverter_plus"
        integration_const.Sensor = type("Sensor", (), {})

        modules = {
            package.__name__: package,
            f"{package.__name__}.__init__": package,
            f"{package.__name__}.const": integration_const,
            "homeassistant": ha,
            "homeassistant.components": components,
            "homeassistant.components.time": ha_time,
            "homeassistant.core": core,
            "homeassistant.const": ha_const,
        }
        with patch.dict(sys.modules, modules):
            # Importing a submodule installs it as package.time, which previously
            # replaced the stdlib time module in the polling method's globals.
            importlib.import_module(f"{package.__name__}.time")
            inverter = package.MustInverter()
            inverter._last_full_refresh = float("-inf")
            inverter._scan_interval = timedelta(seconds=15)
            inverter._callbacks = []
            inverter._consecutive_poll_failures = 0
            inverter._total_poll_failures = 0
            reads = []

            async def connected():
                return True

            async def read(full_refresh):
                reads.append(full_refresh)
                return True, set(), True

            inverter._check_and_reopen = connected
            inverter.read_modbus_data = read
            self.assertTrue(await inverter._async_refresh_modbus_data())
            self.assertEqual(reads, [True])
            self.assertIsNotNone(inverter._last_successful_full_poll)
            self.assertGreaterEqual(inverter._last_poll_duration_ms, 0)
            self.assertEqual(inverter._total_poll_failures, 0)


if __name__ == "__main__":
    unittest.main()
