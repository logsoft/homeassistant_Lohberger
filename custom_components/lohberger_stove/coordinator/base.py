"""
Data update coordinator for lohberger_stove.

Nothing is polled: the stove connects on its own schedule, the server runs a session, and the coordinator publishes
the result. Between sessions it only re-checks availability once a minute.
"""

from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from custom_components.lohberger_stove.api import (
    LohbergerStoveApiClientCommunicationError,
    LohbergerStoveServer,
    LohbergerStoveSessionResult,
    LohbergerStoveWriteNotAllowedError,
)
from custom_components.lohberger_stove.const import (
    CONF_AVAILABILITY_TIMEOUT,
    CONF_COMMAND_DELAY,
    CONF_DATAPOINTS,
    CONF_READ_TIMEOUT,
    DEFAULT_AVAILABILITY_TIMEOUT,
    DEFAULT_COMMAND_DELAY,
    DEFAULT_READ_TIMEOUT,
    DOMAIN,
    LOGGER,
    SCHEDULE_INTERVAL,
    SESSION_TIMEOUT,
    TESTED_FIRMWARE,
)
from custom_components.lohberger_stove.utils.datapoints import Datapoint, RawValue, load_datapoints
from custom_components.lohberger_stove.utils.firmware import parse_firmware
from custom_components.lohberger_stove.utils.schedule import ScheduleSlot, parse_schedule_slot
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import callback
from homeassistant.exceptions import ConfigEntryNotReady, ServiceValidationError
from homeassistant.helpers import device_registry as dr, issue_registry as ir
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

if TYPE_CHECKING:
    from custom_components.lohberger_stove.data import LohbergerStoveConfigEntry
    from homeassistant.core import HomeAssistant

AVAILABILITY_CHECK_INTERVAL = timedelta(minutes=1)


def untested_firmware_issue_id(entry_id: str) -> str:
    """
    Return the repair issue ID for one config entry's untested-firmware warning.

    Returns:
        The issue ID.

    """
    return f"untested_firmware_{entry_id}"


@dataclass(frozen=True, slots=True)
class LohbergerStoveState:
    """Everything entities read: raw values by parameter plus session bookkeeping."""

    values: dict[int, RawValue] = field(default_factory=dict)
    schedule: dict[int, ScheduleSlot] = field(default_factory=dict)
    pending: dict[int, int] = field(default_factory=dict)
    version: str | None = None
    last_seen: datetime | None = None
    sessions: int = 0
    errors: int = 0
    last_session_complete: bool = False


class LohbergerStoveDataUpdateCoordinator(DataUpdateCoordinator[LohbergerStoveState]):
    """Own the stove server and hand its session results to every entity."""

    config_entry: LohbergerStoveConfigEntry

    def __init__(self, hass: HomeAssistant, config_entry: LohbergerStoveConfigEntry) -> None:
        """Set up the coordinator and its server for one config entry."""
        super().__init__(
            hass,
            LOGGER,
            name=DOMAIN,
            config_entry=config_entry,
            update_interval=None,
            always_update=True,
        )
        options = config_entry.options
        self.datapoints: list[Datapoint] = load_datapoints(options.get(CONF_DATAPOINTS, []))
        self.availability_timeout = timedelta(
            minutes=options.get(CONF_AVAILABILITY_TIMEOUT, DEFAULT_AVAILABILITY_TIMEOUT)
        )
        self.data = LohbergerStoveState()
        self.server = LohbergerStoveServer(
            config_entry.data[CONF_HOST],
            config_entry.data[CONF_PORT],
            params=self._params_to_read,
            on_session=self._handle_session,
            read_timeout=float(options.get(CONF_READ_TIMEOUT, DEFAULT_READ_TIMEOUT)),
            command_delay=options.get(CONF_COMMAND_DELAY, DEFAULT_COMMAND_DELAY) / 1000,
            session_timeout=SESSION_TIMEOUT,
            schedule_interval=SCHEDULE_INTERVAL,
        )

    async def async_start(self) -> None:
        """
        Start listening for the stove.

        Raises:
            ConfigEntryNotReady: If the port cannot be bound; HA retries later.

        """
        try:
            await self.server.async_start()
        except LohbergerStoveApiClientCommunicationError as err:
            raise ConfigEntryNotReady(
                translation_domain=DOMAIN,
                translation_key="cannot_listen",
                translation_placeholders={"error": str(err)},
            ) from err
        self.config_entry.async_on_unload(self.server.async_stop)
        self.config_entry.async_on_unload(
            async_track_time_interval(self.hass, self._async_check_availability, AVAILABILITY_CHECK_INTERVAL)
        )

    async def _async_update_data(self) -> LohbergerStoveState:
        """
        Return the current state; the stove pushes, so there is nothing to fetch.

        Returns:
            The state of the last session.

        """
        return self.data

    @property
    def is_connected(self) -> bool:
        """Whether the stove had a session within the availability timeout."""
        last_seen = self.data.last_seen
        return last_seen is not None and dt_util.utcnow() - last_seen <= self.availability_timeout

    @callback
    def async_queue_write(self, param: int, value: int) -> None:
        """
        Queue a write for the next session and show it right away.

        Raises:
            ServiceValidationError: If the parameter is read-only, the value is outside its allowed range, or the
                stove runs firmware that was not tested.

        """
        if self.data.version is not None and not parse_firmware(self.data.version).tested:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="untested_firmware",
                translation_placeholders={"firmware": self.data.version},
            )
        try:
            self.server.queue_write(param, value)
        except LohbergerStoveWriteNotAllowedError as err:
            raise ServiceValidationError(
                translation_domain=DOMAIN,
                translation_key="write_not_allowed",
                translation_placeholders={"param": str(param), "value": str(value)},
            ) from err
        self.async_set_updated_data(replace(self.data, pending=self.server.pending_writes))

    def _params_to_read(self) -> list[int]:
        return [dp.param for dp in self.datapoints if dp.type.readable]

    @callback
    def _handle_session(self, result: LohbergerStoveSessionResult) -> None:
        values = {**self.data.values, **result.values}
        # A write the stove acknowledged holds until the next read says otherwise.
        values |= {param: value for param, value in result.written.items() if param not in result.values}
        schedule = dict(self.data.schedule)
        for slot, reply in result.schedule.items():
            if (parsed := parse_schedule_slot(reply)) is not None:
                schedule[slot] = parsed
        if result.version and result.version != self.data.version:
            self._update_firmware(result.version)
        self.async_set_updated_data(
            LohbergerStoveState(
                values=values,
                schedule=schedule,
                pending=self.server.pending_writes,
                version=result.version or self.data.version,
                last_seen=dt_util.utcnow(),
                sessions=self.data.sessions + 1,
                errors=self.data.errors + result.errors,
                last_session_complete=result.complete,
            )
        )

    def _update_firmware(self, version: str) -> None:
        """Put the firmware on the device and raise or clear the untested-firmware warning."""
        firmware = parse_firmware(version)
        registry = dr.async_get(self.hass)
        device = registry.async_get_device_by_identifier(
            (DOMAIN, self.config_entry.entry_id), self.config_entry.entry_id
        )
        if device is not None:
            registry.async_update_device(
                device.id, sw_version=firmware.software or version, hw_version=firmware.hardware
            )
        issue_id = untested_firmware_issue_id(self.config_entry.entry_id)
        if firmware.tested:
            ir.async_delete_issue(self.hass, DOMAIN, issue_id)
            return
        ir.async_create_issue(
            self.hass,
            DOMAIN,
            issue_id,
            is_fixable=False,
            severity=ir.IssueSeverity.WARNING,
            translation_key="untested_firmware",
            translation_placeholders={"firmware": version, "tested": ", ".join(sorted(TESTED_FIRMWARE))},
        )

    @callback
    def _async_check_availability(self, _now: datetime) -> None:
        self.async_update_listeners()
