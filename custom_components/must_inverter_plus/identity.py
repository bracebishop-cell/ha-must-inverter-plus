"""PV1900 Bridge identity only. No telemetry or invented identifiers."""
import logging

_LOGGER = logging.getLogger(__name__)
SERIAL = "InverterSerialNumber"
KEYS = (SERIAL, "InverterMachineType", "InverterHardwareVersion", "InverterSoftwareVersion")


def valid(serial):
    return type(serial) is int and 0 < serial < 0xFFFFFFFF


class BridgeIdentity:
    def __init__(self, store, endpoint):
        self.store = store
        self.endpoint = endpoint
        self.saved = {}
        self.conflict = False
        self.status = "Waiting for identification"

    async def restore(self, registry_serials):
        try:
            item = await self.store.async_load()
        except Exception:
            _LOGGER.warning("Could not load stored inverter identity", exc_info=True)
            item = None
        prior = {int(s) for s in registry_serials if str(s).isdecimal() and valid(int(s))}
        if len(prior) > 1:
            raise ValueError("Multiple inverter serial numbers on this entry")
        previous = item.get("endpoint") if isinstance(item, dict) else None
        migration = (
            self.endpoint[1] == 1504
            and previous == [self.endpoint[0], 1502, self.endpoint[2]]
        )
        if previous == self.endpoint or migration:
            values = item.get("identity")
            if isinstance(values, dict) and valid(values.get(SERIAL)):
                if prior and values[SERIAL] not in prior:
                    raise ValueError("Saved serial conflicts with the device registry")
                saved = {k: values[k] for k in KEYS if k in values}
                # Commit a port migration only after the stream confirms the serial.
                if not migration:
                    self.saved = saved
                self.status = "Saved identity"
                return saved
        if prior and item is None:
            self.status = "Existing Home Assistant device"
            return {SERIAL: prior.pop()}
        self.expected = next(iter(prior), None)
        return {}

    async def accept(self, values, current):
        serial = values.get(SERIAL)
        if not valid(serial):
            raise ValueError("Invalid serial number")
        expected = current or getattr(self, "expected", None)
        if expected and serial != expected:
            if not self.conflict:
                _LOGGER.error("Bridge serial changed. Readings suspended to protect existing history. Check the inverter and use a new entry for a replacement")
            self.conflict = True
            self.status = "Different serial number"
            return False
        self.conflict = False
        self.status = "Bridge identity received"
        identity = {k: values[k] for k in KEYS if k in values}
        if identity != self.saved:
            try:
                await self.store.async_save({"endpoint": self.endpoint, "identity": identity})
                self.saved = identity
            except Exception:
                _LOGGER.warning("Cannot persist inverter identity", exc_info=True)
        return True
