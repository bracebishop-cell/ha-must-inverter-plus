<img src="custom_components/must_inverter_plus/brand/icon.png" alt="MUST Inverter Plus icon" width="96">

# MUST Inverter Plus

**MUST Inverter Plus** is Brace Bishop's independent Home Assistant integration for MUST hybrid inverters. It is based on the [MUST inverter Home Assistant integration](https://github.com/mukaschultze/ha-must-inverter) by [mukaschultze](https://github.com/mukaschultze). It talks to MUST hybrid inverters locally over Modbus (serial/RS485, TCP or UDP) and runs fully local-first, with no cloud.

This repository is packaged for installation through **Marketplace** as a custom repository.

## v1.1.0 · MUST Bridge push

The Windows Bridge 0.5.0 service schedules every USB read. Plus receives authenticated WebSocket snapshots on connection and after successful reads. Status heartbeats carry the original acquisition times. Home Assistant reconnects automatically and sends no polling requests in this mode.

1. Stop the single-register test. Update the separate Windows service with Setup.exe and choose **Copy pairing key**.
2. Update Plus through HACS and restart Home Assistant. Open **Settings → Devices & services → MUST Inverter Plus → Configure** on the existing entry. Keep its name and select **MUST Bridge (WebSocket)**.
3. Enter the Windows IPv4 address, port **1504** and the pairing key. Keep the existing overload threshold. The inverter serial anchors the entity IDs. Allow the service to acquire it once if unavailable.
4. Check **Communication status** and the **usb_acquired_utc** attribute on a load or PV sensor. A dashboard value can be hours old. Require **freshness** equal to **fresh** for automation decisions. Numeric measurements remain visible until replaced during a session. Disconnecting marks them cached. Alarms, relay states and overload require fresh data. A serial mismatch suspends readings.

Only use a trusted private LAN. The pairing key authenticates the stream and messages. Readings are unencrypted. Keep the key and HA backups private. The service restricts access to the configured HA address. Never forward its ports to the internet. Direct Modbus modes remain available. To switch back, configure TCP with the original host, port 1502, unit and Bridge profile. The settings below apply to Modbus TCP.

## v1.0.7 · Keep dashboard readings through outages

Update through HACS and restart Home Assistant. Keep your existing entry and Windows Bridge. Under Configure → TCP, **Bridge reading cache (minutes)** defaults to **-1** on existing and new Bridge entries. This keeps each numeric reading until its next successful update with no time limit. Choose 0 to require fresh measurements, or 1–60 minutes to retain the last numeric value. A timed limit runs from the latest successful Home Assistant receipt for each measurement. Repeated errors never extend it. The cache starts empty after restart or reload.

**Automation warning** — the same numeric state is visible to dashboards, statistics and automations. A displayed power value may be hours old. For decisions such as switching a geyser, check that the sensor attribute `freshness` equals `fresh` as well as checking its value. Use 0 if an automation requires live readings and cannot check freshness. Faults, operating modes, relay states and overload indications continue to require fresh data.

Add the **Delayed readings** diagnostic to your dashboard to see which readings have aged. Inspect a measurement's `cached`, `freshness`, `last_received_utc` and, for timed caching, `cache_expires_utc` attributes. Cached readings remain delayed or stale until the next successful read. The age is measured from receipt by Home Assistant, which can be later than the USB sample. No cached value is written back to the inverter.

## v1.0.6 · Bridge identity and partial startup

Back up Home Assistant, then update MUST Inverter Plus through HACS and restart Home Assistant. Keep the existing entry, host, port and unit ID. If you use the separate Windows MUST Bridge, update it to 0.4.3 first. For manual installation copy the custom_components/must_inverter_plus directory into /config/custom_components/.

Bridge mode restores only static identification from Home Assistant storage, keyed to this entry, host, port and unit. On first upgrade a single existing serial in the device registry can supply the original entity IDs. When neither is available a valid identity is required once. With an established serial the integration can create entities while individual reads fail. The TCP connection must still work. Missing measurements remain unavailable. The serial is checked via the Bridge TCP cache on each poll. A cache hit does not mean a new USB response. No change to direct serial, UDP or standard TCP polling is intended.

A serial mismatch suspends publication and logs an error. Check the cable and device first. Only accept a genuine replacement in the Windows wizard, then configure a separate HA entry for the replacement so it has its own history. Never reuse a cached serial for a different unit. Keep the original entry for the same inverter. An unreported swap on the same USB adapter can only be detected when the hardware returns identification. Keep dependent automation paused until the physical unit is verified after any cabling changes.

## Communication health

Update through HACS, restart Home Assistant and retain your existing entry. Remove any temporary `critical` log override for this integration to see the initial warning and summaries. Recovery is logged at info level.

| Diagnostic | Meaning |
| --- | --- |
| Communication status | Healthy, degraded, offline after three empty polls, or waiting. Attributes include pending blocks and the latest error. |
| Read success last 100 | Percentage of successful integration read attempts, including fresh bridge cache hits. The Windows dashboard measures USB success separately. |
| Failed reads | Failed attempts since integration setup, including connection failures. |
| Last data received | Latest successful block received by Home Assistant. Individual sensors can be older. |
| Delayed readings | Bridge only. Open the attributes for last-known sensor values, units, freshness and UTC receipt timestamps. Never use historical values as live control inputs. |

The first failure opens an incident. Further failures are grouped into five-minute summaries. Recovery requires three complete polls and successful reads of the affected blocks. Empty polls trigger a 2, 4, then 8 second minimum retry delay starting with the third miss. The next poll runs on the configured timer. Partial data resets the delay.

In Bridge mode, fast readings lose freshness after 8.5 seconds, full readings after 35 seconds, or earlier if their source fails. Static identity stays separate. Only timed caches expire automatically. Check the Windows dashboard for the USB sample age.

## MUST Bridge for PV1900

Use this version with the Windows MUST Bridge service v0.3.2 (earlier compatible read-only profiles remain supported). The Windows service owns the USB connection. Install the integration on Home Assistant, restart Home Assistant and keep the existing Plus entry. Only one program should poll the physical inverter.

In **Settings → Devices & services → MUST Inverter Plus → Configure**, choose PV1900 and TCP. Use the Windows host's LAN address, port **1502**, and the same device ID as the service. Leave the TCP profile on **Automatic**. The Windows service is distributed separately.

| TCP profile | Behaviour |
| --- | --- |
| Automatic | Selects Bridge on port 1502 for PV1900 and autodetect. Other ports and models use standard Modbus. |
| MUST Bridge | Forces the PV1900 read-only profile, including on a forwarded port. |
| Modbus TCP | Standard gateway behaviour. Select this for an ordinary gateway that also uses 1502. |

**Upgrade impact:** Existing PV1900 and autodetect TCP entries on 1502 switch to monitoring only. Review automations that depend on control entities before upgrading. Serial and UDP settings are unchanged.

Bridge mode reads identification words 20000–20005 and eight approved telemetry ranges. It skips charger settings, calibration and inverter controls, loads sensor and binary sensor platforms only, and refuses writes. On the Windows diagnostics page the six-word identity count should rise and the legacy 17-word count should stop increasing. Counters are cumulative. If USB timeouts continue, export the bridge log. This update corrects the request format and cannot restore a silent USB connection.

## ✅ Works alongside the upstream integration

MUST Inverter Plus uses its own integration domain, **`must_inverter_plus`**, and lives in its own folder, `custom_components/must_inverter_plus`.

- It **can be installed alongside** the upstream integration from mukaschultze/ha-must-inverter (domain `must_inverter`). The two do not share a folder, domain, devices or entities.
- Its unique IDs, device identifiers, event name (`must_inverter_plus_overload_detected`) and default device name ("MUST Inverter Plus …") are distinct from upstream, so its entities get their own entity IDs.
- **Existing `must_inverter` config entries do not carry over.** MUST Inverter Plus is a separate integration, so you must add it fresh: **Settings → Devices & services → Add integration → MUST Inverter Plus**.
- Because it is a new integration, **entity IDs will change** compared with the `must_inverter` entities. Update any dashboards, automations, scripts or history-based cards that use the old entity IDs.
- The overload event was renamed from `must_inverter_overload_detected` to `must_inverter_plus_overload_detected`. Update any automations that listen for `must_inverter_overload_detected` from this integration so they listen for `must_inverter_plus_overload_detected` instead.
- Both integrations poll the same inverter if you point them at the same serial port or Modbus gateway. Most USB/RS485 adapters and Wi-Fi dongles only allow one connection at a time, so running both against one inverter at once can cause read errors. Disable or remove one of them if you see communication errors.
- If you see connection or read errors, it is recommended to disable or remove the upstream integration's config entry for the same inverter.

## ⚠️ Breaking change in v1.0.0

Earlier versions of this repository (v0.3.0, "MUST Inverter (Custom)") used the upstream domain `must_inverter`. v1.0.0 renames the domain to `must_inverter_plus`. If you installed v0.3.0, remove it, install MUST Inverter Plus, and add the integration fresh. Its entity IDs will be different.

If you installed v0.3.0, **delete the old `custom_components/must_inverter` folder after updating**. The Marketplace leaves that folder behind when the repository is updated, and while it is there it clashes with the upstream `must_inverter` integration. Then restart Home Assistant.

## ⚠️ Safety note

**Never read MUST registers 10009–10100 or 20017–20100.** Reading those ranges can shut the inverter down immediately, and the charger may stop working afterwards (all registers return zeroes). Recovery requires disconnecting grid, batteries and PV and restarting the inverter. Do not add polling or scans that cover these ranges, for example with a generic Modbus sensor.

## Install with Marketplace

1. Open **Marketplace**, then the **three dots** menu (top right), then **Custom repositories**.
2. Paste the repository URL: `https://github.com/bracebishop-cell/ha-must-inverter-plus`
3. Choose type **Integration** and click **Add**.
4. Find **MUST Inverter Plus** in Marketplace and click **Download**.
5. **Restart** Home Assistant.
6. Go to **Settings → Devices & services → Add integration**, search for **MUST Inverter Plus**, and configure it.

### Manual install

Copy the folder `custom_components/must_inverter_plus` from this repository into the `custom_components` folder of your Home Assistant configuration directory, then restart Home Assistant and add **MUST Inverter Plus** under **Settings → Devices & services → Add integration**.

## Development

The tests live in the root `tests/` folder and run without Home Assistant installed:

```bash
python3 -m unittest discover -s tests
```

## Credits and license

- Original integration: [mukaschultze/ha-must-inverter](https://github.com/mukaschultze/ha-must-inverter), copyright Samuel Schultze (@mukaschultze). Thank you for the upstream work.
- Custom modifications: Brace Bishop (@bracebishop-cell).

Licensed under the MIT License, the same as upstream. See [LICENSE](LICENSE).
