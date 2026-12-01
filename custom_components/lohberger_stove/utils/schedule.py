"""
The stove's heating schedule: six slots read with `GETPARAM2,<slot>` and written with `SETTIMES2,<slot>,...`.

A reply is `start_hour,start_minute,end_hour,end_minute,days,mode`, e.g. `7,23,9,30,123,3`; a write sends the same six
fields. Hours of 255 or a days value of 0 mean the slot is unused; the stove's own app turns a slot off by writing
days 0 (or all zeros), which reads back with hours of 255. `days` is a bitmask with one bit per weekday, bit 0 for Monday. The meaning of `mode`
(seen: 3 and 255) is unknown, so a write sends back the mode that was read.
"""

from dataclasses import dataclass
from datetime import time

SCHEDULE_PARAM = 2
SCHEDULE_SLOTS = 6
UNUSED = 255
WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
ALL_DAYS_MASK = (1 << len(WEEKDAYS)) - 1


@dataclass(frozen=True, slots=True)
class ScheduleSlot:
    """One slot of the heating schedule."""

    start: str | None
    end: str | None
    days_mask: int
    mode: int
    raw: str

    @property
    def active(self) -> bool:
        """Whether the slot has times and at least one day."""
        return self.start is not None and self.end is not None and self.days_mask != 0

    @property
    def days(self) -> str:
        """The days bitmask as seven 0/1 characters, Monday first."""
        return "".join("1" if self.days_mask >> bit & 1 else "0" for bit in range(7))

    @property
    def weekdays(self) -> list[str]:
        """The days the slot applies to, as `mon` to `sun`."""
        return [day for bit, day in enumerate(WEEKDAYS) if self.days_mask >> bit & 1]

    @property
    def start_time(self) -> time | None:
        """The start as a time, or None when the slot has none."""
        return None if self.start is None else time.fromisoformat(self.start)

    @property
    def end_time(self) -> time | None:
        """The end as a time, or None when the slot has none."""
        return None if self.end is None else time.fromisoformat(self.end)


def schedule_command(slot: int) -> str:
    """
    Return the command that reads one slot.

    Returns:
        The command text.

    """
    return f"GETPARAM{SCHEDULE_PARAM},{slot}"


def schedule_write_command(slot: int, fields: str) -> str:
    """
    Return the command that writes one slot.

    Args:
        slot: The slot, 0-based.
        fields: The six comma-separated fields, as in `ScheduleSlot.raw`.

    Returns:
        The command text.

    """
    return f"SETTIMES{SCHEDULE_PARAM},{slot},{fields}"


def parse_schedule_slot(reply: str) -> ScheduleSlot | None:
    """
    Parse one `GETPARAM2,<slot>` reply.

    Returns:
        The slot, or None when the reply does not have six numbers.

    """
    try:
        start_h, start_m, end_h, end_m, days, mode = (int(part) for part in reply.split(","))
    except ValueError:
        return None
    return ScheduleSlot(
        start=_time(start_h, start_m),
        end=_time(end_h, end_m),
        days_mask=days,
        mode=mode,
        raw=reply,
    )


def build_schedule_slot(start: time | None, end: time | None, weekdays: list[str], mode: int) -> ScheduleSlot:
    """
    Build the slot to write. Without weekdays it is turned off (days 0, the times kept); without times, all zeros.

    Args:
        start: When heating starts.
        end: When heating ends.
        weekdays: The days, as `mon` to `sun`.
        mode: The mode field, sent back unchanged.

    Returns:
        The slot, with `raw` holding the six fields to send.

    """
    days_mask = sum(1 << WEEKDAYS.index(day) for day in set(weekdays))
    if start is None or end is None:
        return ScheduleSlot(start=None, end=None, days_mask=0, mode=mode, raw=f"0,0,0,0,0,{mode}")
    raw = f"{start.hour},{start.minute},{end.hour},{end.minute},{days_mask},{mode}"
    return ScheduleSlot(
        start=_time(start.hour, start.minute),
        end=_time(end.hour, end.minute),
        days_mask=days_mask,
        mode=mode,
        raw=raw,
    )


def is_schedule_write_allowed(slot: int, fields: str) -> bool:
    """
    Check a schedule write: a real slot, six numbers, valid times, a days mask of seven bits and a one-byte mode.

    Returns:
        Whether `SETTIMES2,<slot>,<fields>` may be sent.

    """
    try:
        start_h, start_m, end_h, end_m, days, mode = (int(part) for part in fields.split(","))
    except ValueError:
        return False
    return (
        0 <= slot < SCHEDULE_SLOTS
        and all(0 <= hour <= 23 for hour in (start_h, end_h))
        and all(0 <= minute <= 59 for minute in (start_m, end_m))
        and 0 <= days <= ALL_DAYS_MASK
        and 0 <= mode <= UNUSED
    )


def _time(hour: int, minute: int) -> str | None:
    if hour == UNUSED or not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"
