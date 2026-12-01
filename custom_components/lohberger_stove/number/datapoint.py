"""Number for a writable numeric datapoint."""

from typing import TYPE_CHECKING

from custom_components.lohberger_stove.entity import LohbergerStoveDatapointEntity
from custom_components.lohberger_stove.entity_utils.conversions import to_enum
from homeassistant.components.number import NumberDeviceClass, NumberEntity, NumberEntityDescription, NumberMode

if TYPE_CHECKING:
    from custom_components.lohberger_stove.coordinator import LohbergerStoveDataUpdateCoordinator
    from custom_components.lohberger_stove.utils.datapoints import Datapoint


class LohbergerStoveDatapointNumber(NumberEntity, LohbergerStoveDatapointEntity):
    """
    Set a parameter to a number within the configured range, narrowed to what the write allowlist permits.

    The value is multiplied by the scale and rounded before it is sent, and queued until the next stove session.
    """

    _description_class = NumberEntityDescription

    def __init__(self, coordinator: LohbergerStoveDataUpdateCoordinator, datapoint: Datapoint) -> None:
        """Initialize the number from its datapoint."""
        super().__init__(coordinator, datapoint)
        self._attr_native_min_value, self._attr_native_max_value = datapoint.allowed_number_range() or (
            datapoint.min_value,
            datapoint.max_value,
        )
        self._attr_native_step = datapoint.step
        self._attr_native_unit_of_measurement = datapoint.unit
        self._attr_device_class = to_enum(NumberDeviceClass, datapoint.device_class)
        self._attr_mode = to_enum(NumberMode, datapoint.mode) or NumberMode.AUTO

    @property
    def native_value(self) -> float | None:
        """Return the scaled value, or the queued one."""
        raw = self.raw_value
        if isinstance(raw, str):
            return None
        value = self.datapoint.raw_to_number(raw)
        return None if value is None else float(value)

    async def async_set_native_value(self, value: float) -> None:
        """Queue the new value."""
        self._queue_write(self.datapoint.number_to_raw(value))
