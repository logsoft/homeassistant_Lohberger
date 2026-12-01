"""The `set_schedule_slot` action: change the times and weekdays of one heating schedule slot."""

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from custom_components.lohberger_stove.data import LohbergerStoveConfigEntry
    from homeassistant.core import ServiceCall

ATTR_CLEAR = "clear"
ATTR_END = "end"
ATTR_SLOT = "slot"
ATTR_START = "start"
ATTR_WEEKDAYS = "weekdays"


async def async_handle_set_schedule_slot(entry: LohbergerStoveConfigEntry, call: ServiceCall) -> None:
    """
    Queue the change for the next stove session; fields left out keep their current value.

    The coordinator raises a translated `ServiceValidationError` when the slot was not read yet, the result is
    incomplete or invalid, or the stove runs untested firmware.
    """
    entry.runtime_data.coordinator.async_set_schedule_slot(
        call.data[ATTR_SLOT] - 1,
        start=call.data.get(ATTR_START),
        end=call.data.get(ATTR_END),
        weekdays=call.data.get(ATTR_WEEKDAYS),
        clear=call.data[ATTR_CLEAR],
    )
