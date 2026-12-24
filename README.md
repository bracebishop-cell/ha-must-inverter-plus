<img src="custom_components/must_inverter_plus/brand/icon.png" alt="MUST Inverter Plus icon" width="96">

# MUST Inverter Plus

**MUST Inverter Plus** is Brace Bishop's independent Home Assistant integration for MUST hybrid inverters. It is based on the [MUST inverter Home Assistant integration](https://github.com/mukaschultze/ha-must-inverter) by [mukaschultze](https://github.com/mukaschultze). It talks to MUST hybrid inverters locally over Modbus (serial/RS485, TCP or UDP) and runs fully local-first, with no cloud.

This repository is packaged for installation through **Marketplace** as a custom repository.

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
