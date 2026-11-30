"""Select for a writable datapoint with named values."""

from typing import TYPE_CHECKING

from custom_components.lohberger_stove.entity import LohbergerStoveDatapointEntity
from homeassistant.components.select import SelectEntity, SelectEntityDescription

if TYPE_CHECKING:
    from custom_components.lohberger_stove.coordinator import LohbergerStoveDataUpdateCoordinator
    from custom_components.lohberger_stove.utils.datapoints import Datapoint


class LohbergerStoveDatapointSelect(SelectEntity, LohbergerStoveDatapointEntity):
    """Choose one of the labels configured for a parameter; the matching raw value is queued for the stove."""

    _description_class = SelectEntityDescription

    def __init__(self, coordinator: LohbergerStoveDataUpdateCoordinator, datapoint: Datapoint) -> None:
        """Initialize the select from its datapoint."""
        super().__init__(coordinator, datapoint)
        self._attr_options = list(datapoint.options.values())
        self._raw_by_label = {label: raw for raw, label in datapoint.options.items()}

    @property
    def current_option(self) -> str | None:
        """Return the label of the raw value, or None for a value without a label."""
        raw = self.raw_value
        if isinstance(raw, float) and raw.is_integer():
            raw = int(raw)
        if not isinstance(raw, int):
            return None
        return self.datapoint.options.get(raw)

    async def async_select_option(self, option: str) -> None:
        """Queue the raw value of the chosen label."""
        self._queue_write(self._raw_by_label[option])
