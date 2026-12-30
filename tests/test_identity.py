"""Exercise actual Bridge identity helper and integration polling without HA."""
import importlib.util
import types
import unittest
from unittest.mock import Mock
from test_pv1900_realtime import inverter_for, ROOT

spec = importlib.util.spec_from_file_location("must_identity", ROOT / "identity.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
SERIAL = module.SERIAL


class Memory:
    value = None
    saves = 0

    async def async_load(self):
        return self.value

    async def async_save(self, value):
        self.saves += 1
        self.value = value


class Client:
    serial = None

    async def read_holding_registers(self, *, address, count, device_id):
        data = {20000: 0x5056, 20001: 1900, 20003: self.serial, 113: 78, 25215: 1200}
        return types.SimpleNamespace(
            isError=lambda: address != 113 and address != 25201 and not (address == 20000 and self.serial is not None),
            registers=[data.get(i,0) for i in range(address,address+count)]
        )


class IdentityTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.store = Memory()
        self.client = Client()

    async def device(self, prior=(), endpoint="A"):
        inv = inverter_for(self.client)
        inv._bridge_mode = True
        inv.has_extra_registers = False
        inv.identity = module.BridgeIdentity(self.store, [endpoint, 1502, 4])
        inv.data = await inv.identity.restore(prior)
        inv.health = Mock()
        inv._callbacks = []
        return inv

    async def test_wait_for_first_identity(self):
        inv = await self.device()
        self.assertFalse((await inv._read_modbus_data(True))[0])
        self.assertIsNone(self.store.value)

    async def test_existing_device_partial_startup(self):
        inv = await self.device(["35"])
        ok, _, complete = await inv._read_modbus_data(True)
        self.assertTrue(ok and not complete)
        self.assertEqual(inv.data[SERIAL], 35)
        self.assertEqual(inv.data["StateOfCharge"],78)

    async def test_identity_only_restore(self):
        inv = await self.device()
        self.client.serial = 92
        await inv._read_modbus_data(True)
        await inv._read_modbus_data(False)
        self.assertEqual(self.store.saves,1)
        self.client.serial = None
        reboot = await self.device()
        self.assertEqual(reboot.data[SERIAL],92)
        self.assertNotIn("StateOfCharge",reboot.data)
        self.assertTrue((await reboot._read_modbus_data(True))[0])
        self.assertEqual((await self.device(endpoint="B")).data,{})

    async def test_replacement_blocks_fast_read(self):
        inv = await self.device([77])
        self.client.serial = 77
        await inv._read_modbus_data(True)
        self.client.serial = 99
        self.assertFalse((await inv._read_modbus_data(False))[0])
        self.assertTrue(inv.identity.conflict)
        self.assertNotIn("PLoad",inv.data)
        self.assertEqual(self.store.value["identity"][SERIAL],77)
        self.client.serial = None
        self.assertFalse((await inv._read_modbus_data(True))[0])
        self.client.serial = 77
        self.assertTrue((await inv._read_modbus_data(True))[0])
        self.assertFalse(inv.identity.conflict)

    async def test_invalid_identity(self):
        inv = await self.device()
        for value in (0, 0xFFFFFFFF, None, True):
            with self.assertRaises(ValueError):
                await inv.identity.accept({SERIAL:value},None)
        with self.assertRaises(ValueError):
            await self.device([12,17])
