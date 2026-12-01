"""Actions of lohberger_stove, registered once in `async_setup` so they exist even while no entry is loaded."""

from typing import TYPE_CHECKING

import probatio

from custom_components.lohberger_stove.const import DOMAIN
from custom_components.lohberger_stove.utils.schedule import SCHEDULE_SLOTS, WEEKDAYS
from homeassistant.const import ATTR_DEVICE_ID
from homeassistant.core import ServiceCall, callback
from homeassistant.helpers import config_validation as cv, service

from .set_schedule_slot import (
    ATTR_CLEAR,
    ATTR_END,
    ATTR_SLOT,
    ATTR_START,
    ATTR_WEEKDAYS,
    async_handle_set_schedule_slot,
)

if TYPE_CHECKING:
    from custom_components.lohberger_stove.data import LohbergerStoveConfigEntry
    from homeassistant.core import HomeAssistant

SERVICE_SET_SCHEDULE_SLOT = "set_schedule_slot"

SET_SCHEDULE_SLOT_SCHEMA = probatio.Schema(
    {
        probatio.Required(ATTR_DEVICE_ID): cv.string,
        probatio.Required(ATTR_SLOT): probatio.All(probatio.Coerce(int), probatio.Range(min=1, max=SCHEDULE_SLOTS)),
        probatio.Optional(ATTR_START): cv.time,
        probatio.Optional(ATTR_END): cv.time,
        probatio.Optional(ATTR_WEEKDAYS): probatio.All(cv.ensure_list, [probatio.In(WEEKDAYS)]),
        probatio.Optional(ATTR_CLEAR, default=False): cv.boolean,
    }
)


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the integration's actions."""

    async def handle_set_schedule_slot(call: ServiceCall) -> None:
        _device, entry = service.async_get_device_and_config_entry(
            hass, DOMAIN, call.data[ATTR_DEVICE_ID], include_child_devices=False
        )
        config_entry: LohbergerStoveConfigEntry = entry
        await async_handle_set_schedule_slot(config_entry, call)

    if not hass.services.has_service(DOMAIN, SERVICE_SET_SCHEDULE_SLOT):
        hass.services.async_register(
            DOMAIN,
            SERVICE_SET_SCHEDULE_SLOT,
            handle_set_schedule_slot,
            schema=SET_SCHEDULE_SLOT_SCHEMA,
        )
