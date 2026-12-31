# Set up MUST Inverter Plus

[Installation](../README.md#install-with-marketplace) · [Updates](updates.md) · [Connection problems](troubleshooting.md)

Choose a single owner for the USB adapter. Use direct serial if Home Assistant owns the port. For a PV1900 connected to Windows, use the separate [MUST Bridge installer](https://github.com/bracebishop-cell/ha-must-inverter-plus/releases/latest). Choose the newest compatible Bridge version listed for the release. The Windows executable is separate from the Home Assistant ZIP.

For Bridge push, copy the pairing key from Setup and configure the existing Plus entry for **MUST Bridge (WebSocket)**. Enter the Windows LAN address and port 1504. Only use this on a trusted LAN. Verify that the Bridge shows a push client and that the USB timestamp changes.

Cached readings can outlast the connection. Require the attribute `freshness` to equal `fresh` before using them in live decisions. Review the [inverter safety guidance](../README.md) before enabling controls.
