from __future__ import annotations

from homeassistant import data_entry_flow
from homeassistant.components.repairs import RepairsFlow
from homeassistant.core import HomeAssistant


class NoSerialNumber(RepairsFlow):
    """Handler for an issue fixing flow."""

    def __init__(self, hass: HomeAssistant, data: dict[str, str | int | float | None] | None) -> None:
        """Initialize the flow."""
        self._hass = hass
        self._data = data

    async def async_step_init(self, user_input: dict[str, str] | None = None) -> data_entry_flow.FlowResult:
        """Refuse the unsafe serial-number repair path.

        Some inverter registers cannot safely be restored after being written.
        A repair flow must never modify the inverter identity automatically.
        """
        return self.async_abort(reason="serial_number_writes_disabled")

    async def async_step_confirm(self, user_input: dict[str, str] | None = None) -> data_entry_flow.FlowResult:
        """Keep the legacy confirm step safe if Home Assistant resumes it."""
        return self.async_abort(reason="serial_number_writes_disabled")


async def async_create_fix_flow(
    hass: HomeAssistant,
    issue_id: str,
    data: dict[str, str | int | float | None] | None,
) -> RepairsFlow:
    """Create flow."""
    if issue_id == "no_serial_number":
        return NoSerialNumber(hass, data)
    raise ValueError(f"Unsupported repair issue: {issue_id}")
