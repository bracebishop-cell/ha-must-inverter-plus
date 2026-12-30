"""Authenticated, read-only MUST Bridge snapshot stream for trusted LANs."""
import asyncio
from datetime import datetime
import hmac
from ipaddress import IPv4Address
import json
import re
import secrets

SIZES = {25201: 79, 15201: 21, 16205: 4, 113: 2}


def words(values, size):
    if not isinstance(values, list) or len(values) != size or any(
        type(word) is not int or not 0 <= word <= 65535 for word in values
    ):
        raise ValueError("Unexpected register payload")


def validate(frame):
    if frame["v"] != 1 or not re.fullmatch("[a-f0-9]{32}", frame["session"]):
        raise ValueError("Unexpected protocol")
    if frame["id"] is not None:
        words(frame["id"], 6)
    if not 1 <= frame["unit"] <= 247 or any(
        type(frame[k]) is not int or frame[k] < 0 for k in ("ok", "failed", "unit", "recent", "recent_ok", "misses", "attempt_ms")
    ) or any(type(frame[k]) is not bool for k in ("blocked", "paused")):
        raise ValueError("Invalid status")
    seen = set()
    for block in frame["blocks"]:
        addr = block["a"]
        if addr in seen or type(block["age_ms"]) is not int or block["age_ms"] < 0:
            raise ValueError("Invalid sample")
        if type(block["ttl_ms"]) is not int or not 0 < block["ttl_ms"] <= 35000:
            raise ValueError("Invalid freshness window")
        seen.add(addr)
        words(block["words"], SIZES[addr])
        if datetime.fromisoformat(block["ts"].replace("Z", "+00:00")).tzinfo is None:
            raise ValueError("Missing timestamp offset")
    return frame


async def snapshots(session, host, port, key):
    if not re.fullmatch("[a-f0-9]{64}", key):
        raise ValueError("Invalid pairing key format")

    def sign(text):
        return hmac.digest(key.encode(), text.encode(), "sha256").hex()

    url = f"ws://{IPv4Address(host)}:{int(port)}/v1"
    async with session.ws_connect(url, max_msg_size=16384, compress=0) as ws:
        nonce = await asyncio.wait_for(ws.receive_str(), 6)
        if not re.fullmatch("[a-f0-9]{64}", nonce):
            raise ValueError("Invalid challenge")
        client = secrets.token_hex(16)
        context = f"{nonce}:{client}:"
        await ws.send_str(client + ":" + sign("auth:" + context))
        seq = 0
        while True:
            raw = await asyncio.wait_for(ws.receive_str(), 7)
            mac, _, payload = raw.partition(":")
            seq += 1
            if not hmac.compare_digest(mac, sign(f"data:{context}{seq}:{payload}")):
                raise ValueError("Invalid message authentication")
            yield validate(json.loads(payload))
