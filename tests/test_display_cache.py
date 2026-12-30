"""Exercise the real measurement entity and communication clock together."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

from test_communication import module
from test_sensor_text import make_sensor


class DisplayCacheTest(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.health = module.Communication(Mock(), lambda: self.now)
        self.health.cache_seconds = 300
        self.sensor = self.entity("PLoad", 1850)

    def entity(self, key, value):
        sensor = make_sensor(key, value)
        inv = sensor._inverter
        inv.identity = SimpleNamespace(conflict=False)
        inv._bridge_mode = True
        inv.health = self.health
        inv.is_fresh = lambda k: not inv.identity.conflict and self.health.state(k) == "fresh"
        return sensor

    def test_failures_hold_without_advancing_time(self):
        h, s = self.health, self.sensor
        self.assertFalse(s.available)
        h.success("25201/26", ["PLoad"], 8.5)
        initial = s.extra_state_attributes
        self.assertFalse(initial["cached"])
        for self.now in (2, 5, 59, 60, 299):
            h.fail("25201/26", "Modbus 11")
            self.assertTrue(s.available)
            self.assertEqual(s.native_value, 1850)
            attrs = s.extra_state_attributes
            self.assertTrue(attrs["cached"])
            self.assertEqual(attrs["freshness"], "delayed" if self.now < 60 else "stale")
            self.assertEqual(attrs["last_received_utc"], initial["last_received_utc"])
            self.assertEqual(attrs["cache_expires_utc"], initial["cache_expires_utc"])
            list(h.changed())
        self.now = 300
        self.assertEqual(list(h.changed()), ["PLoad"])
        self.assertFalse(s.available)
        s._inverter.data["PLoad"] = 0
        h.success("25201/26", ["PLoad"], 8.5)
        self.assertTrue(s.available)
        self.assertEqual(s.native_value, 0)
        self.assertFalse(s.extra_state_attributes["cached"])

    def test_outage_and_independent_recovery(self):
        h = self.health
        soc = self.entity("StateOfCharge", 60)
        h.success("113/2", ["StateOfCharge"], 35)
        h.success("25201/26", ["PLoad"], 8.5)
        self.now = 10
        h.fail("connection", "disconnected")
        self.assertEqual(list(h.changed()), ["PLoad"])
        self.assertTrue(self.sensor.available)
        self.assertTrue(self.sensor.extra_state_attributes["cached"])
        self.assertFalse(soc.extra_state_attributes["cached"])
        self.now = 80
        h.success("25201/79", ["PLoad"], 35)
        self.assertTrue(soc.extra_state_attributes["cached"])
        self.assertFalse(self.sensor.extra_state_attributes["cached"])
        self.now = 301
        self.assertFalse(soc.available)
        self.assertTrue(self.sensor.available)

    def test_strict_and_configurable_limits(self):
        self.health.success("a", ["PLoad"], 8.5)
        self.now = 15
        self.health.cache_seconds = 0
        self.assertFalse(self.sensor.available)
        self.health.cache_seconds = 600
        self.now = 599
        self.assertTrue(self.sensor.available)
        self.now = 600
        self.assertFalse(self.sensor.available)

    def test_excludes_faults_modes_conflicts_and_non_bridge(self):
        for key, value in [("WorkState", 1), ("InverterErrorMessage", "None"), ("InverterWarningMessage", "High")]:
            s = self.entity(key, value)
            self.health.success("a", [key], 8.5)
            self.health.fail("a", "timeout")
            self.assertFalse(s.available)
        self.health.success("a", ["PLoad"], 8.5)
        self.now = 20
        self.sensor._inverter.identity.conflict = True
        self.assertFalse(self.sensor.available)
        self.sensor._inverter.identity.conflict = False
        self.sensor._inverter._bridge_mode = False
        self.assertFalse(self.sensor.available)

    def test_unlimited_keeps_measurements_across_long_silence(self):
        h, s = self.health, self.sensor
        h.cache_seconds = -60
        self.assertFalse(s.available)
        h.success("25201/26", ["PLoad"], 8.5)
        timestamp = s.extra_state_attributes["last_received_utc"]
        for self.now in (10, 60, 300, 3600, 86400):
            h.fail("25201/26", "Modbus 11")
            h.finish(False, False)
            self.assertTrue(s.available)
            self.assertEqual(s.native_value, 1850)
            self.assertTrue(s.extra_state_attributes["cached"])
            self.assertNotIn("cache_expires_utc", s.extra_state_attributes)
            self.assertEqual(s.extra_state_attributes["last_received_utc"], timestamp)
        self.assertEqual(h.state("PLoad"), "stale")
        self.assertEqual(h.diagnostics()["communication"], "offline")
        s._inverter.data["PLoad"] = 234
        h.success("25201/26", ["PLoad"], 8.5)
        self.assertEqual(s.native_value, 234)
        self.assertFalse(s.extra_state_attributes["cached"])
