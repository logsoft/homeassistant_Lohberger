"""Sensor for a read-only datapoint."""

from typing import TYPE_CHECKING

from custom_components.lohberger_stove.entity import LohbergerStoveDatapointEntity
from custom_components.lohberger_stove.entity_utils.conversions import to_enum
from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass

if TYPE_CHECKING:
    from custom_components.lohberger_stove.coordinator import LohbergerStoveDataUpdateCoordinator
    from custom_components.lohberger_stove.utils.datapoints import Datapoint


class LohbergerStoveDatapointSensor(SensorEntity, LohbergerStoveDatapointEntity):
    """Show one stove parameter, scaled and rounded as configured."""

    _description_class = SensorEntityDescription

    def __init__(self, coordinator: LohbergerStoveDataUpdateCoordinator, datapoint: Datapoint) -> None:
        """Initialize the sensor from its datapoint."""
        super().__init__(coordinator, datapoint)
        self._attr_native_unit_of_measurement = datapoint.unit
        self._attr_device_class = to_enum(SensorDeviceClass, datapoint.device_class)
        self._attr_state_class = to_enum(SensorStateClass, datapoint.state_class)
        self._attr_suggested_display_precision = datapoint.precision
        # A unit, device class or state class makes HA expect a number; text replies are then dropped.
        self._numeric = bool(datapoint.unit or self._attr_device_class or self._attr_state_class)

    @property
    def native_value(self) -> float | int | str | None:
        """Return the scaled value, or the raw text for parameters that are not numeric."""
        raw = self.raw_value
        if isinstance(raw, str):
            return None if self._numeric else raw
        return self.datapoint.raw_to_number(raw)
