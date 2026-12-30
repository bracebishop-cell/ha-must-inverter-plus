"""Exercise the Bridge path without loading Home Assistant."""
import ast
import asyncio
from datetime import datetime, timezone
import logging
from pathlib import Path
import runpy
import unittest
from unittest.mock import AsyncMock

from test_mapper import MAPPER

ROOT = Path(__file__).resolve().parents[1] / "custom_components" / "must_inverter_plus"
protocol = runpy.run_path(str(ROOT / "push.py"))
identity = runpy.run_path(str(ROOT / "identity.py"))
Communication = runpy.run_path(str(ROOT / "communication.py"))["Communication"]


def integration():
    tree = ast.parse((ROOT / "__init__.py").read_text())
    cls = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "MustInverter")
    cls.body = [m for m in cls.body if m.name in {
        "_snapshot", "_freeze", "_diagnostic_update", "_expire_readings", "is_fresh",
        "_publish_updated_data", "async_add_must_inverter_plus_sensor",
    }]
    ns = {**vars(MAPPER), "IDENTITY_KEYS": identity["KEYS"], "callback": lambda f: f,
          "datetime": datetime, "timezone": timezone, "_LOGGER": logging.getLogger("push")}
    exec(compile(ast.Module(body=[cls], type_ignores=[]), "integration", "exec"), ns)
    return ns["MustInverter"]()


class PushTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.clock = 100
        inv = self.inv = integration()
        inv._push = inv._bridge_mode = True
        inv._seen, inv.data, inv._callbacks = {}, {}, []
        inv.health = Communication(logging.getLogger("health"), lambda: self.clock)
        inv.health.cache_seconds = -1
        inv.identity = identity["BridgeIdentity"](AsyncMock(), ["host", 1504, 4])
        self.calls = []
        inv._handle_overload_state = lambda: self.calls.append("alarm")
        inv.async_add_must_inverter_plus_sensor(lambda: self.calls.append("sensor"), "PLoad")
        self.frame = {
            "session": "f" * 32, "unit": 4, "v": 1, "blocked": False, "paused": False,
            "id": [0x5056, 1900, 1, 3, 123, 100], "ok": 4, "failed": 1,
            "recent": 5, "recent_ok": 4, "attempt_ms": 40, "misses": 0,
            "blocks": [{"a": a, "age_ms": 100, "ttl_ms": 8500 if a == 16205 else 35000,
                        "ts": "2026-12-30T08:00:00.1234567Z", "words": list(range(n))}
                       for a, n in protocol["SIZES"].items()],
        }

    async def test_migrate_tcp_identity(self):
        identity_store = self.inv.identity
        identity_store.store.async_load.return_value = {
            "endpoint": ["host", 1502, 4], "identity": {"InverterSerialNumber": 65539}
        }
        self.inv.data.update(await identity_store.restore(["65539"]))
        self.assertEqual(self.inv.data["InverterSerialNumber"], 65539)
        await self.inv._snapshot(self.frame)
        identity_store.store.async_save.assert_awaited_once()
        self.assertEqual(identity_store.store.async_save.call_args.args[0]["endpoint"], ["host", 1504, 4])

    async def test_no_repoll_or_duplicate_receipt(self):
        inv = self.inv
        await inv._snapshot(protocol["validate"](self.frame))
        self.assertEqual(inv.data["PV1ChargerPower"], 7)
        self.assertEqual(inv.data["PV2ChargerPower"], 3)
        self.assertEqual(inv.data["PLoad"], 14)
        self.assertEqual(inv._stats["read_success"], 80)
        self.clock += 20
        await inv._snapshot(self.frame)
        self.assertEqual(self.calls, ["alarm", "sensor"])
        self.clock += 16
        self.assertFalse(inv.is_fresh("PLoad"))
        self.assertFalse(inv.is_fresh("GridRelayState"))
        self.clock += 86400
        self.assertTrue(inv.health.can_display("PLoad"))
        self.assertIn("08:00:00", inv.health.details("PLoad", 14)["usb_acquired_utc"])

    async def test_disconnect_and_recovery(self):
        inv = self.inv
        await inv._snapshot(self.frame)
        inv._freeze("offline")
        await inv._snapshot(self.frame)
        self.assertFalse(inv.is_fresh("LoadPercent"))
        self.frame["blocks"][0]["ts"] = "2026-12-30T08:01:00Z"
        await inv._snapshot(self.frame)
        self.assertTrue(inv.is_fresh("LoadPercent"))
        self.assertFalse(inv.is_fresh("PV2Voltage"))
        self.frame["id"][3] += 1
        await inv._snapshot(self.frame)
        self.assertTrue(inv.identity.conflict)
        self.assertNotIn("PLoad", inv.data)

    async def test_expired_initial_snapshot(self):
        self.frame["blocks"][0]["age_ms"] = 90000
        await self.inv._snapshot(self.frame)
        self.assertEqual(self.calls, ["sensor"])
        self.assertTrue(self.inv.health.can_display("PLoad"))

    def test_reject_partial_or_unexpected_block(self):
        self.frame["blocks"][0]["words"].pop()
        with self.assertRaises(ValueError):
            protocol["validate"](self.frame)
        self.frame["blocks"][0]["a"] = 20101
        with self.assertRaises(KeyError):
            protocol["validate"](self.frame)
