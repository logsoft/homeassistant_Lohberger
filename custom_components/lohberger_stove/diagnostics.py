"""
Diagnostics support for lohberger_stove.

https://contributors.home-assistant.io/core/integrations/diagnostics/
"""

from typing import TYPE_CHECKING, Any

from homeassistant.const import CONF_HOST
from homeassistant.helpers.redact import async_redact_data

if TYPE_CHECKING:
    from homeassistant.core import HomeAssistant

    from .data import LohbergerStoveConfigEntry

TO_REDACT = {CONF_HOST, "peer"}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant,
    entry: LohbergerStoveConfigEntry,
) -> dict[str, Any]:
    """
    Return diagnostics for a config entry.

    Returns:
        The redacted entry configuration, the session statistics and the last raw values.

    """
    coordinator = entry.runtime_data.coordinator
    state = coordinator.data

    return {
        "entry": {
            "version": entry.version,
            "minor_version": entry.minor_version,
            "state": str(entry.state),
            "data": async_redact_data(entry.data, TO_REDACT),
            "options": async_redact_data(entry.options, TO_REDACT),
        },
        "stove": {
            "connected": coordinator.is_connected,
            "version": state.version,
            "last_seen": state.last_seen.isoformat() if state.last_seen else None,
            "sessions": state.sessions,
            "errors": state.errors,
            "last_session_complete": state.last_session_complete,
            "pending_writes": {str(param): value for param, value in state.pending.items()},
            "pending_schedule": {str(slot + 1): slot_state.raw for slot, slot_state in state.pending_schedule.items()},
            "raw_values": {str(param): value for param, value in sorted(state.values.items())},
        },
    }
