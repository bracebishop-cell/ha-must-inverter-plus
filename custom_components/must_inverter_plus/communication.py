"""Local read health. Bridge push uses actual USB timestamps. Modbus uses HA receipt time."""
from collections import deque
from datetime import datetime, timezone, timedelta
from time import monotonic


class Communication:
    def __init__(self, logger, clock=monotonic):
        self.log = logger
        self.clock = clock
        self.cache_seconds = 0
        self.results = deque(maxlen=100)
        self.failures = self.empty = self.clean = self.count = 0
        self.retry_at = self.summary_at = 0
        self.problem = None
        self.pending = set()
        self.receipts = {}
        self.sources = {}
        self.states = {}
        self.last_error = None
        self.received = None

    def fail(self, block, reason):
        now = self.clock()
        self.failures += 1
        self.count += 1
        self.clean = 0
        self.results.append(0)
        self.last_error = f"{block} ({reason})"
        self.pending.add(block)
        for key, source in self.sources.items():
            if source == block:
                self.receipts[key][1] = 0
        if self.problem is None:
            self.problem = now
            self.summary_at = now + 300
            self.log.warning("Inverter communication degraded at %s. Repeats grouped for five minutes.", self.last_error)
        elif now >= self.summary_at:
            self.summary(now)

    def summary(self, now):
        self.log.warning("Inverter communication still degraded. %d failures in this interval. Latest %s", self.count, self.last_error)
        self.count = 0
        self.summary_at = now + 300

    def success(self, block, keys, ttl):
        self.results.append(1)
        self.pending.discard(block)
        self.pending.discard("connection")
        now = self.clock()
        self.received = datetime.now(timezone.utc)
        for key in keys:
            self.sources[key] = block
            self.receipts[key] = [now, now + ttl, self.received]
            self.states[key] = "fresh"

    def acquired(self, block, values, ttl, age, stamp):
        start = self.clock() - age
        if self.received is None or stamp > self.received:
            self.received = stamp
        for key in values:
            self.sources[key] = block
            self.receipts[key] = [start, start + ttl, stamp]
            self.states[key] = self.state(key)

    def finish(self, complete, any_data):
        now = self.clock()
        self.empty = 0 if any_data else self.empty + 1
        self.retry_at = now + (min(8, 2 ** min(3, self.empty - 2)) if self.empty >= 3 else 0)
        self.clean = self.clean + 1 if complete and any_data else 0
        if self.problem is not None:
            if self.clean >= 3 and not self.pending:
                self.log.info("Inverter communication recovered after %.0f seconds", now - self.problem)
                self.problem = None
                self.count = 0
            elif now >= self.summary_at and self.count:
                self.summary(now)

    def state(self, key):
        if key not in self.receipts:
            return "unavailable"
        start, deadline, _ = self.receipts[key]
        now = self.clock()
        if now < deadline:
            return "fresh"
        age = now - start
        if self.cache_seconds >= 0 and age >= (self.cache_seconds or 300):
            return "unavailable"
        return "delayed" if age < 60 else "stale"

    def can_display(self, key):
        """Keep the original HA receipt time, even across repeated failures."""
        return self.cache_seconds != 0 and self.state(key) in ("delayed", "stale")

    def changed(self):
        for key in self.receipts:
            status = self.state(key)
            if self.states.get(key) != status:
                self.states[key] = status
                yield key

    def details(self, key, value):
        status = self.state(key)
        info = {"freshness": status}
        if key in self.receipts:
            info["last_received_utc"] = self.receipts[key][2].isoformat()
            if isinstance(self.sources.get(key), int):
                info["usb_acquired_utc"] = info["last_received_utc"]
            if self.cache_seconds > 0:
                expires = self.receipts[key][2] + timedelta(seconds=self.cache_seconds)
                info["cache_expires_utc"] = expires.isoformat()
            if status in ("delayed", "stale"):
                info["last_known_value"] = value
        return info

    def diagnostics(self):
        return {
            "read_success": round(sum(self.results) * 100 / len(self.results), 1) if self.results else None,
            "failed_reads": self.failures,
            "communication": "offline" if self.empty >= 3 else "degraded" if self.problem is not None else "healthy" if self.results else "waiting",
            "last_received": self.received,
        }
