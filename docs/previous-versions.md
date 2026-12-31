# Previous Bridge releases

## v1.0.7 · Keep dashboard readings through outages

Update through HACS and restart Home Assistant. Keep your existing entry and Windows Bridge. Under Configure → TCP, **Bridge reading cache (minutes)** defaults to **-1** on existing and new Bridge entries. This keeps each numeric reading until its next successful update with no time limit. Choose 0 to require fresh measurements, or 1–60 minutes to retain the last numeric value. A timed limit runs from the latest successful Home Assistant receipt for each measurement. Repeated errors never extend it. The cache starts empty after restart or reload.

**Automation warning** — the same numeric state is visible to dashboards, statistics and automations. A displayed power value may be hours old. For decisions such as switching a geyser, check that the sensor attribute `freshness` equals `fresh` as well as checking its value. Use 0 if an automation requires live readings and cannot check freshness. Faults, operating modes, relay states and overload indications continue to require fresh data.

Add the **Delayed readings** diagnostic to your dashboard to see which readings have aged. Inspect a measurement's `cached`, `freshness`, `last_received_utc` and, for timed caching, `cache_expires_utc` attributes. Cached readings remain delayed or stale until the next successful read. The age is measured from receipt by Home Assistant, which can be later than the USB sample. No cached value is written back to the inverter.

## v1.0.6 · Bridge identity and partial startup

Back up Home Assistant, then update MUST Inverter Plus through HACS and restart Home Assistant. Keep the existing entry, host, port and unit ID. If you use the separate Windows MUST Bridge, update it to 0.4.3 first. For manual installation copy the custom_components/must_inverter_plus directory into /config/custom_components/.

Bridge mode restores only static identification from Home Assistant storage, keyed to this entry, host, port and unit. On first upgrade a single existing serial in the device registry can supply the original entity IDs. When neither is available a valid identity is required once. With an established serial the integration can create entities while individual reads fail. The TCP connection must still work. Missing measurements remain unavailable. The serial is checked via the Bridge TCP cache on each poll. A cache hit does not mean a new USB response. No change to direct serial, UDP or standard TCP polling is intended.

A serial mismatch suspends publication and logs an error. Check the cable and device first. Only accept a genuine replacement in the Windows wizard, then configure a separate HA entry for the replacement so it has its own history. Never reuse a cached serial for a different unit. Keep the original entry for the same inverter. An unreported swap on the same USB adapter can only be detected when the hardware returns identification. Keep dependent automation paused until the physical unit is verified after any cabling changes.
