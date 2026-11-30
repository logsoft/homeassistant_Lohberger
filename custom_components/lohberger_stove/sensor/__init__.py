"""Sensor platform for lohberger_stove."""

from typing import TYPE_CHECKING

from custom_components.lohberger_stove.utils.datapoints import DatapointType

from .datapoint import LohbergerStoveDatapointSensor
from .diagnostic import ENTITY_DESCRIPTIONS, LohbergerStoveDiagnosticSensor

# Read-only platform: values arrive from the coordinator, nothing is fetched per entity.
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
    """Set up one sensor per sensor datapoint, plus the connection diagnostics."""
    coordinator = entry.runtime_data.coordinator
    async_add_entities(
        [
            *(LohbergerStoveDiagnosticSensor(coordinator, description) for description in ENTITY_DESCRIPTIONS),
            *(
                LohbergerStoveDatapointSensor(coordinator, datapoint)
                for datapoint in coordinator.datapoints
                if datapoint.type is DatapointType.SENSOR
            ),
        ]
    )
