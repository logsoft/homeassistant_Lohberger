"""Switch platform for lohberger_stove."""

from typing import TYPE_CHECKING

from custom_components.lohberger_stove.utils.datapoints import DatapointType
from custom_components.lohberger_stove.utils.schedule import SCHEDULE_SLOTS, WEEKDAYS

from .datapoint import LohbergerStoveDatapointSwitch
from .schedule_weekday import LohbergerStoveScheduleWeekday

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
    """Set up one entity per switch datapoint, and one per weekday of every schedule slot."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        LohbergerStoveDatapointSwitch(coordinator, datapoint)
        for datapoint in coordinator.datapoints
        if datapoint.type is DatapointType.SWITCH
    )
    async_add_entities(
        LohbergerStoveScheduleWeekday(coordinator, slot, day) for slot in range(SCHEDULE_SLOTS) for day in WEEKDAYS
    )
