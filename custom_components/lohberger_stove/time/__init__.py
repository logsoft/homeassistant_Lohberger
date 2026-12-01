"""Time platform for lohberger_stove: the start and end of each heating schedule slot."""

from typing import TYPE_CHECKING

from custom_components.lohberger_stove.utils.schedule import SCHEDULE_SLOTS

from .schedule import LohbergerStoveScheduleTime, ScheduleBoundary

# Writes only queue a command in memory, so they can run in parallel.
PARALLEL_UPDATES = 0

if TYPE_CHECKING:
    from custom_components.lohberger_stove.data import LohbergerStoveConfigEntry
    from homeassistant.core import HomeAssistant
    from homeassistant.helpers.entity_platform import AddEntitiesCallback


async def async_setup_entry(
    hass: HomeAssistant,
    entry: LohbergerStoveConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up a start and an end time for every schedule slot."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        LohbergerStoveScheduleTime(coordinator, slot, boundary)
        for slot in range(SCHEDULE_SLOTS)
        for boundary in ScheduleBoundary
    )
