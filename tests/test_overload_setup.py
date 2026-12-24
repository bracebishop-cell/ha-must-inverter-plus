"""Test overload entity creation after an incomplete initial read."""

import ast
import unittest
from pathlib import Path
from types import SimpleNamespace


def load_setup():
    """Load the platform setup function without requiring Home Assistant."""
    source = (Path(__file__).resolve().parents[1] / "custom_components" / "must_inverter_plus" / "binary_sensor.py").read_text()
    module = ast.parse(source)
    setup = next(node for node in module.body if isinstance(node, ast.AsyncFunctionDef) and node.name == "async_setup_entry")
    namespace = {
        "DOMAIN": "must_inverter_plus",
        "Platform": SimpleNamespace(BINARY_SENSOR="binary_sensor"),
        "MustInverterBinarySensor": lambda inverter, sensor: ("binary", sensor.name),
        "MustInverterOverloadSensor": lambda inverter: ("overload", inverter),
    }
    exec(compile(ast.Module(body=[setup], type_ignores=[]), "binary_sensor.py", "exec"), namespace)
    return namespace["async_setup_entry"]


class OverloadSetupTest(unittest.IsolatedAsyncioTestCase):
    async def test_load_sensor_is_created_even_when_initial_read_failed(self):
        inverter = SimpleNamespace(data={})
        sensors = [SimpleNamespace(name="LoadPercent", platform="sensor")]
        hass = SimpleNamespace(data={"must_inverter_plus": {"entry": {"inverter": inverter, "sensors": sensors}}})
        entities = []

        await load_setup()(hass, SimpleNamespace(entry_id="entry"), entities.extend)

        self.assertEqual(entities, [("overload", inverter)])

    async def test_sensor_is_not_created_when_model_has_no_load_percent(self):
        inverter = SimpleNamespace(data={})
        hass = SimpleNamespace(data={"must_inverter_plus": {"entry": {"inverter": inverter, "sensors": []}}})
        entities = []

        await load_setup()(hass, SimpleNamespace(entry_id="entry"), entities.extend)

        self.assertEqual(entities, [])
