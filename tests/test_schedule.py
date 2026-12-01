"""Parsing and building heating schedule slots."""

from datetime import time

import pytest

from custom_components.lohberger_stove.utils.schedule import (
    build_schedule_slot,
    is_schedule_write_allowed,
    parse_schedule_slot,
    schedule_command,
    schedule_write_command,
)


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


@pytest.mark.unit
def test_build_active_slot() -> None:
    """A slot with times and weekdays is written as the stove's six fields, keeping the mode."""
    slot = build_schedule_slot(time(6, 5), time(9, 30), ["fri", "mon", "mon"], 3)

    assert slot.raw == "6,5,9,30,17,3"
    assert (slot.start, slot.end, slot.weekdays) == ("06:05", "09:30", ["mon", "fri"])
    assert schedule_write_command(2, slot.raw) == "SETTIMES2,2,6,5,9,30,17,3"


@pytest.mark.unit
@pytest.mark.parametrize(
    ("start", "end", "weekdays"),
    [
        pytest.param(None, time(9), ["mon"], id="no-start"),
        pytest.param(time(6), None, ["mon"], id="no-end"),
    ],
)
def test_build_unused_slot(start: time | None, end: time | None, weekdays: list[str]) -> None:
    """Without times or days the slot is written as all zeros, the way the stove's own app clears one."""
    slot = build_schedule_slot(start, end, weekdays, 255)

    assert slot.raw == "0,0,0,0,0,255"
    assert not slot.active


@pytest.mark.unit
def test_build_slot_without_weekdays() -> None:
    """Without weekdays the slot is turned off with days 0, keeping its times, as the stove's own app does."""
    slot = build_schedule_slot(time(0), time(2), [], 3)

    assert slot.raw == "0,0,2,0,0,3"
    assert not slot.active


@pytest.mark.unit
@pytest.mark.parametrize(
    ("slot", "fields", "allowed"),
    [
        pytest.param(0, "7,23,9,30,123,3", True, id="recorded"),
        pytest.param(5, "0,0,0,0,0,255", True, id="clear"),
        pytest.param(6, "7,23,9,30,123,3", False, id="slot-too-high"),
        pytest.param(-1, "7,23,9,30,123,3", False, id="slot-negative"),
        pytest.param(0, "24,0,9,30,123,3", False, id="hour-too-high"),
        pytest.param(0, "7,60,9,30,123,3", False, id="minute-too-high"),
        pytest.param(0, "7,23,9,30,128,3", False, id="days-too-many-bits"),
        pytest.param(0, "7,23,9,30,123,256", False, id="mode-too-high"),
        pytest.param(0, "7,23,9,30,123", False, id="five-fields"),
        pytest.param(0, "7,23,9,30,123,3;GETPARAM1", False, id="injected"),
    ],
)
def test_schedule_write_allowlist(slot: int, fields: str, allowed: bool) -> None:
    """Only real slots with valid fields may be written."""
    assert is_schedule_write_allowed(slot, fields) is allowed
