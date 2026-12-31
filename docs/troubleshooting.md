# Troubleshoot MUST Inverter Plus

| Symptom | First check |
| --- | --- |
| No push client | Confirm the Windows host address, port 1504, permitted HA guest and pairing key. |
| Zero TCP reads | In push mode, check the push client count and USB acquisition timestamp instead. |
| Dashboard values stay constant | Check freshness and the last valid USB reply in Bridge diagnostics. A cached number can be hours old. |
| The serial port is busy | Verify that only one service owns the adapter. Check USB passthrough and other integrations. |
| Serial number changed | Verify the physical inverter before accepting a replacement. Keep a separate history for a different device. |

For a support request include versions, transport, last valid timestamp and a redacted log. Remove all keys, identifiers and addresses. [Setup](setup.md) · [Recovery](updates.md)
