# MUST Inverter (Custom)

Brace Bishop's custom version of the [MUST inverter Home Assistant integration](https://github.com/mukaschultze/ha-must-inverter) by [mukaschultze](https://github.com/mukaschultze). It talks to MUST hybrid inverters locally over Modbus (serial/RS485, TCP or UDP) and runs fully local-first, with no cloud.

This repository is packaged for installation through **Marketplace** as a custom repository.

## ⚠️ Same domain as upstream: `must_inverter`

This custom version uses the **same integration domain, `must_inverter`**, as the upstream integration from mukaschultze/ha-must-inverter.

- You **cannot install both at the same time**. Home Assistant loads only one `custom_components/must_inverter` folder.
- If you already have the upstream integration installed, **remove it first** (Marketplace → MUST Inverter → Remove, or delete `custom_components/must_inverter`), then restart Home Assistant before installing this one.
- Your existing MUST inverter config entries, entities and history **carry over**, because the domain and entity setup stay the same. You do not need to set the inverter up again.
- If you switch back to upstream later, remove this version first in the same way.

## ⚠️ Safety note

**Never read MUST registers 10009–10100 or 20017–20100.** Reading those ranges can shut the inverter down immediately, and the charger may stop working afterwards (all registers return zeroes). Recovery requires disconnecting grid, batteries and PV and restarting the inverter. Do not add polling or scans that cover these ranges, for example with a generic Modbus sensor.

## Install with Marketplace

1. Open **Marketplace**, then the **three dots** menu (top right), then **Custom repositories**.
2. Paste the repository URL: `https://github.com/bracebishop-cell/ha-must-inverter-custom`
3. Choose type **Integration** and click **Add**.
4. Find **MUST Inverter (Custom)** in Marketplace and click **Download**.
5. **Restart** Home Assistant.
6. Go to **Settings → Devices & services → Add integration**, search for **Must Inverter**, and configure it (skip this if your existing config entry carried over).

### Manual install

Copy the folder `custom_components/must_inverter` from this repository into the `custom_components` folder of your Home Assistant configuration directory, then restart Home Assistant.

## Development

The tests live in the root `tests/` folder and run without Home Assistant installed:

```bash
python3 -m unittest discover -s tests
```

## Credits and license

- Original integration: [mukaschultze/ha-must-inverter](https://github.com/mukaschultze/ha-must-inverter), copyright Samuel Schultze (@mukaschultze). Thank you for the upstream work.
- Custom modifications: Brace Bishop (@bracebishop-cell).

Licensed under the MIT License, the same as upstream. See [LICENSE](LICENSE).
