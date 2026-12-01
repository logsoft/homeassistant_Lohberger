"""
The stove's heating schedule: six slots read with `GETPARAM2,<slot>`.

A reply is `start_hour,start_minute,end_hour,end_minute,days,mode`, e.g. `7,23,9,30,123,3`. Hours of 255 or a days
value of 0 mean the slot is unused. `days` is a bitmask with one bit per weekday; which bit is which day is not known
yet, so it is shown as bits. The meaning of `mode` (seen: 3 and 255) is unknown too.
"""

from dataclasses import dataclass

SCHEDULE_PARAM = 2
SCHEDULE_SLOTS = 6
UNUSED = 255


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
        """The days bitmask as seven 0/1 characters, bit 0 first."""
        return "".join("1" if self.days_mask >> bit & 1 else "0" for bit in range(7))


def schedule_command(slot: int) -> str:
    """
    Return the command that reads one slot.

    Returns:
        The command text.

    """
    return f"GETPARAM{SCHEDULE_PARAM},{slot}"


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


def _time(hour: int, minute: int) -> str | None:
    if hour == UNUSED or not (0 <= hour <= 23 and 0 <= minute <= 59):
        return None
    return f"{hour:02d}:{minute:02d}"
