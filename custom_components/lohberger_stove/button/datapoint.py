"""Button that writes one fixed value to a parameter."""

from custom_components.lohberger_stove.entity import LohbergerStoveDatapointEntity
from homeassistant.components.button import ButtonEntity, ButtonEntityDescription


class LohbergerStoveDatapointButton(ButtonEntity, LohbergerStoveDatapointEntity):
    """Queue `SETPARAM<param>=<press value>` for the next stove session when pressed."""

    _description_class = ButtonEntityDescription

    async def async_press(self) -> None:
        """Queue the configured value."""
        self._queue_write(self.datapoint.press_value)
