import importlib.util
import unittest
from pathlib import Path
from unittest.mock import Mock

source = Path(__file__).resolve().parents[1] / "custom_components/must_inverter_plus/communication.py"
spec = importlib.util.spec_from_file_location("communication", source)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class CommunicationTest(unittest.TestCase):
    def setUp(self):
        self.t = 0
        self.log = Mock()
        self.health = module.Communication(self.log, lambda: self.t)

    def test_flood_and_recovery(self):
        h = self.health
        for i in range(17971):
            self.t = i / 4
            h.fail("25201/26", "Modbus 11")
        self.assertEqual(self.log.warning.call_count, 15)
        self.assertEqual(h.failures, 17971)
        self.assertEqual(h.diagnostics()["read_success"], 0)
        for _ in range(4):
            h.success("113/2", ["StateOfCharge"], 35)
            h.finish(True, True)
        self.log.info.assert_not_called()
        for _ in range(3):
            h.success("25201/26", ["PLoad"], 8.5)
            h.finish(True, True)
        self.log.info.assert_called_once()
        self.assertEqual(h.diagnostics()["read_success"], 7)

    def test_independent_expiry(self):
        h = self.health
        h.success("113/2", ["soc"], 35)
        h.success("25201/26", ["load"], 8.5)
        self.t = 9
        self.assertEqual(list(h.changed()), ["load"])
        self.assertEqual(h.state("soc"), "fresh")
        self.assertEqual(h.details("load", 42)["last_known_value"], 42)
        self.t = 60
        self.assertEqual(h.state("load"), "stale")
        self.t = 300
        self.assertEqual(h.state("load"), "unavailable")
        self.assertNotIn("last_known_value", h.details("load", 42))

    def test_backoff_and_partial_recovery(self):
        h = self.health
        for delay in [0, 0, 2, 4, 8, 8]:
            h.fail("connection", "timeout")
            h.finish(False, False)
            self.assertEqual(h.retry_at-self.t, delay)
            self.t = h.retry_at
        h.success("113/2", ["soc"], 35)
        h.finish(False, True)
        self.assertEqual(h.retry_at, self.t)
        self.assertEqual(h.diagnostics()["communication"], "degraded")


class BridgePollTest(unittest.IsolatedAsyncioTestCase):
    async def test_partial_block_delivery_and_log_grouping(self):
        from test_incremental_publish import IncrementalPublishTest
        from types import SimpleNamespace
        inv = IncrementalPublishTest().make_inverter()
        inv._bridge_mode = True
        inv.health = module.Communication(Mock())
        inv._callbacks = []
        seen = set()

        async def read(*, address, count, device_id):
            seen.add((address, count))
            return SimpleNamespace(isError=lambda: address != 25201, exception_code=11, registers=[0]*count)

        inv._client.read_holding_registers = read
        for _ in range(20):
            ready, keys, complete = await inv._read_modbus_data(False)
            self.assertTrue(ready)
            self.assertFalse(complete)
            self.assertIn("PLoad", keys)
        self.assertEqual(inv.health.failures, 60)
        self.assertEqual(inv.health.diagnostics()["read_success"], 25)
        inv.health.log.warning.assert_called_once()
        self.assertEqual(seen, {(25201,26),(25273,2),(15205,4),(16205,4)})
