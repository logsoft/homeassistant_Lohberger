"""Switch for a writable on/off datapoint."""

from typing import Any

from custom_components.lohberger_stove.entity import LohbergerStoveDatapointEntity
from homeassistant.components.switch import SwitchEntity, SwitchEntityDescription


class LohbergerStoveDatapointSwitch(SwitchEntity, LohbergerStoveDatapointEntity):
    """
    Turn a parameter on or off.

    The stove only listens while it is connected, so a change is queued and sent at the next session. Until then
    the switch shows the requested state and `pending_write` is true.
    """

    _description_class = SwitchEntityDescription

    @property
    def is_on(self) -> bool | None:
        """Compare the raw value, or the queued one, with the configured on and off values."""
        raw = self.raw_value
        if raw == self.datapoint.on_value:
            return True
        if raw == self.datapoint.off_value:
            return False
        return None

    async def async_turn_on(self, **kwargs: Any) -> None:
        """Queue the on value."""
        self._queue_write(self.datapoint.on_value)

    async def async_turn_off(self, **kwargs: Any) -> None:
        """Queue the off value."""
        self._queue_write(self.datapoint.off_value)
