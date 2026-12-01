"""
The last start and end time of every schedule slot, kept across restarts.

A slot turned off by deselecting every weekday may read back from the stove without its times, so the integration
keeps them itself: selecting a weekday again brings the slot back with the times it had.
"""

from datetime import time
from typing import TYPE_CHECKING

from custom_components.lohberger_stove.const import DOMAIN
from homeassistant.helpers.storage import Store

if TYPE_CHECKING:
    from custom_components.lohberger_stove.utils.schedule import ScheduleSlot
    from homeassistant.core import HomeAssistant

STORAGE_VERSION = 1
SAVE_DELAY = 10


def schedule_times_store(hass: HomeAssistant, entry_id: str) -> Store[dict[str, list[str]]]:
    """
    Return the store that holds one config entry's schedule times.

    Returns:
        The store.

    """
    return Store(hass, STORAGE_VERSION, f"{DOMAIN}.{entry_id}.schedule_times")


class LohbergerStoveScheduleTimes:
    """Remember the times of every slot that had valid ones, and forget them when a slot is cleared."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Set up an empty memory; `async_load` fills it."""
        self._store = schedule_times_store(hass, entry_id)
        self._times: dict[int, tuple[time, time]] = {}

    async def async_load(self) -> None:
        """Load the times saved before the last restart; unreadable entries are skipped."""
        stored = await self._store.async_load() or {}
        for slot, (start, end) in stored.items():
            try:
                self._times[int(slot)] = (time.fromisoformat(start), time.fromisoformat(end))
            except ValueError:
                continue

    def get(self, slot: int) -> tuple[time, time] | None:
        """Return the slot's last known start and end."""
        return self._times.get(slot)

    def remember(self, slot: int, schedule_slot: ScheduleSlot) -> None:
        """Keep the slot's times when it has a valid start before its end."""
        times = slot_times(schedule_slot)
        if times is None or self._times.get(slot) == times:
            return
        self._times[slot] = times
        self._save()

    def forget(self, slot: int) -> None:
        """Drop the slot's times."""
        if self._times.pop(slot, None) is not None:
            self._save()

    async def async_save(self) -> None:
        """Write the times now, so an unload or reload does not lose a save that was still delayed."""
        await self._store.async_save(self._data())

    def _save(self) -> None:
        self._store.async_delay_save(self._data, SAVE_DELAY)

    def _data(self) -> dict[str, list[str]]:
        return {
            str(slot): [start.isoformat(timespec="minutes"), end.isoformat(timespec="minutes")]
            for slot, (start, end) in self._times.items()
        }


def slot_times(schedule_slot: ScheduleSlot) -> tuple[time, time] | None:
    """
    Return a slot's start and end when both are set and the start is earlier.

    Returns:
        The times, or None for an unused or cleared slot.

    """
    start, end = schedule_slot.start_time, schedule_slot.end_time
    if start is None or end is None or start >= end:
        return None
    return start, end
