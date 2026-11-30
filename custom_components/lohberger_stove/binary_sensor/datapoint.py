"""Binary sensor for a datapoint with one raw value for on and one for off."""

from typing import TYPE_CHECKING

from custom_components.lohberger_stove.entity import LohbergerStoveDatapointEntity
from custom_components.lohberger_stove.entity_utils.conversions import to_enum
from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)

if TYPE_CHECKING:
    from custom_components.lohberger_stove.coordinator import LohbergerStoveDataUpdateCoordinator
    from custom_components.lohberger_stove.utils.datapoints import Datapoint


class LohbergerStoveDatapointBinarySensor(BinarySensorEntity, LohbergerStoveDatapointEntity):
    """On when the raw value equals the on value, off when it equals the off value, unknown otherwise."""

    _description_class = BinarySensorEntityDescription

    def __init__(self, coordinator: LohbergerStoveDataUpdateCoordinator, datapoint: Datapoint) -> None:
        """Initialize the binary sensor from its datapoint."""
        super().__init__(coordinator, datapoint)
        self._attr_device_class = to_enum(BinarySensorDeviceClass, datapoint.device_class)

    @property
    def is_on(self) -> bool | None:
        """Compare the raw value with the configured on and off values."""
        raw = self.raw_value
        if raw == self.datapoint.on_value:
            return True
        if raw == self.datapoint.off_value:
            return False
        return None
