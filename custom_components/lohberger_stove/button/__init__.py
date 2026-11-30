"""Button platform for lohberger_stove."""

from typing import TYPE_CHECKING

from custom_components.lohberger_stove.utils.datapoints import DatapointType

from .datapoint import LohbergerStoveDatapointButton

# Presses only queue a command in memory, so they can run in parallel.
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
    """Set up one entity per button datapoint."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        LohbergerStoveDatapointButton(coordinator, datapoint)
        for datapoint in coordinator.datapoints
        if datapoint.type is DatapointType.BUTTON
    )
