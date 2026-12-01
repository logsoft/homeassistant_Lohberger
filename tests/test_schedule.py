"""Parsing the heating schedule replies."""

import pytest

from custom_components.lohberger_stove.utils.schedule import parse_schedule_slot, schedule_command


@pytest.mark.unit
def test_active_slot() -> None:
    """A recorded slot: times, the days as bits (bit 0 = Monday) and the unknown last field."""
    slot = parse_schedule_slot("7,23,9,30,123,3")

    assert slot is not None
    assert (slot.start, slot.end, slot.days_mask, slot.mode) == ("07:23", "09:30", 123, 3)
    assert slot.days == "1101111"
    assert slot.weekdays == ["mon", "tue", "thu", "fri", "sat", "sun"]
    assert slot.active


@pytest.mark.unit
@pytest.mark.parametrize(
    "reply",
    [
        pytest.param("255,255,255,255,0,255", id="unused"),
        pytest.param("255,255,255,255,0,3", id="unused-mode-3"),
        pytest.param("0,0,2,0,0,3", id="no-days"),
    ],
)
def test_inactive_slot(reply: str) -> None:
    """Hours of 255 or no days mean the slot is not used."""
    slot = parse_schedule_slot(reply)

    assert slot is not None
    assert not slot.active


@pytest.mark.unit
@pytest.mark.parametrize("reply", ["", "ERR", "1,2,3", "a,b,c,d,e,f"])
def test_malformed_reply(reply: str) -> None:
    """Anything but six numbers is not a slot."""
    assert parse_schedule_slot(reply) is None


@pytest.mark.unit
def test_schedule_command() -> None:
    """Slots are read as parameter 2 with the slot number."""
    assert schedule_command(3) == "GETPARAM2,3"
