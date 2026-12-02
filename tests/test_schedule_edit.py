"""Editing the heating schedule through the time entities and the set_schedule_slot action."""

import asyncio
from typing import Any

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lohberger_stove.const import DOMAIN
from homeassistant.const import ATTR_DEVICE_ID, ATTR_ENTITY_ID
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr

PREFIX = "lohberger_pellet_stove"


async def run_session(hass: HomeAssistant, entry: MockConfigEntry, stove: Any) -> None:
    """Let the fake stove run one session and wait until the coordinator has published it."""
    coordinator = entry.runtime_data.coordinator
    before = coordinator.data.sessions
    await stove.session()
    for _ in range(100):
        if coordinator.data.sessions > before:
            break
        await asyncio.sleep(0.01)
    await hass.async_block_till_done()


def device_id(device_registry: dr.DeviceRegistry, entry: MockConfigEntry) -> str:
    """
    Return the stove's device ID.

    Returns:
        The device ID.

    """
    device = device_registry.async_get_device_by_identifier((DOMAIN, entry.entry_id), entry.entry_id)
    assert device is not None
    return device.id


async def set_slot(hass: HomeAssistant, **data: Any) -> None:
    """Call the set_schedule_slot action."""
    await hass.services.async_call(DOMAIN, "set_schedule_slot", data, blocking=True)


async def test_time_entities_show_the_slots(hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any) -> None:
    """Each slot has a start and an end time; an unused slot shows none."""
    await run_session(hass, init_integration, stove)

    assert hass.states.get(f"time.{PREFIX}_schedule_slot_1_1_start_time").state == "07:23:00"
    assert hass.states.get(f"time.{PREFIX}_schedule_slot_1_2_end_time").state == "09:30:00"
    assert hass.states.get(f"time.{PREFIX}_schedule_slot_5_1_start_time").state == "unknown"


async def test_setting_a_time_writes_the_slot(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any
) -> None:
    """A new start keeps the end, the weekdays and the mode, and is shown as pending until the stove takes it."""
    await run_session(hass, init_integration, stove)

    await hass.services.async_call(
        "time",
        "set_value",
        {ATTR_ENTITY_ID: f"time.{PREFIX}_schedule_slot_1_1_start_time", "time": "06:45"},
        blocking=True,
    )
    start = hass.states.get(f"time.{PREFIX}_schedule_slot_1_1_start_time")
    assert start.state == "06:45:00"
    assert start.attributes["pending_write"] is True
    assert hass.states.get(f"sensor.{PREFIX}_schedule_slot_1").state == "06:45–09:30"

    stove.received.clear()
    stove.replies |= {"SETTIMES2,0,6,45,9,30,123,3": b"OK", "GETPARAM2,0": b"6,45,9,30,123,3"}
    await run_session(hass, init_integration, stove)

    assert stove.received[1] == "SETTIMES2,0,6,45,9,30,123,3"
    assert hass.states.get(f"time.{PREFIX}_schedule_slot_1_1_start_time").attributes["pending_write"] is False
    assert hass.states.get(f"sensor.{PREFIX}_schedule_slot_1").state == "06:45–09:30"


async def test_action_sets_up_an_unused_slot(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any, device_registry: dr.DeviceRegistry
) -> None:
    """The action sets times and weekdays together, which an unused slot needs."""
    await run_session(hass, init_integration, stove)

    await set_slot(
        hass,
        **{ATTR_DEVICE_ID: device_id(device_registry, init_integration)},
        slot=5,
        start="06:00",
        end="08:00",
        weekdays=["sat", "sun"],
    )

    sensor = hass.states.get(f"sensor.{PREFIX}_schedule_slot_5")
    assert sensor.state == "06:00–08:00"
    assert sensor.attributes["weekdays"] == ["sat", "sun"]
    assert init_integration.runtime_data.coordinator.server.pending_schedule == {4: "6,0,8,0,96,3"}


async def test_action_clears_a_slot(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any, device_registry: dr.DeviceRegistry
) -> None:
    """Clearing writes the slot as unused, keeping its mode."""
    await run_session(hass, init_integration, stove)

    await set_slot(hass, **{ATTR_DEVICE_ID: device_id(device_registry, init_integration)}, slot=2, clear=True)

    assert hass.states.get(f"sensor.{PREFIX}_schedule_slot_2").state == "off"
    assert init_integration.runtime_data.coordinator.server.pending_schedule == {1: "0,0,0,0,0,3"}


async def test_action_without_weekdays_turns_the_slot_off(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any, device_registry: dr.DeviceRegistry
) -> None:
    """Deselecting every weekday turns the slot off and keeps its times, even when the stove reads back none."""
    await run_session(hass, init_integration, stove)
    stove_device = device_id(device_registry, init_integration)

    await set_slot(hass, **{ATTR_DEVICE_ID: stove_device}, slot=1, weekdays=[])

    assert hass.states.get(f"sensor.{PREFIX}_schedule_slot_1").state == "off"
    assert hass.states.get(f"time.{PREFIX}_schedule_slot_1_1_start_time").state == "07:23:00"

    stove.received.clear()
    stove.replies |= {"SETTIMES2,0,7,23,9,30,0,3": b"OK", "GETPARAM2,0": b"255,255,255,255,0,3"}
    await run_session(hass, init_integration, stove)

    assert stove.received[1] == "SETTIMES2,0,7,23,9,30,0,3"
    sensor = hass.states.get(f"sensor.{PREFIX}_schedule_slot_1")
    assert sensor.state == "off"
    assert sensor.attributes["pending_write"] is False
    assert (sensor.attributes["start"], sensor.attributes["end"]) == ("07:23", "09:30")
    assert hass.states.get(f"time.{PREFIX}_schedule_slot_1_2_end_time").state == "09:30:00"

    await set_slot(hass, **{ATTR_DEVICE_ID: stove_device}, slot=1, weekdays=["mon"])

    assert hass.states.get(f"sensor.{PREFIX}_schedule_slot_1").state == "07:23–09:30"
    assert init_integration.runtime_data.coordinator.server.pending_schedule == {0: "7,23,9,30,1,3"}


async def test_kept_times_survive_a_restart(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any, device_registry: dr.DeviceRegistry
) -> None:
    """The times of a slot turned off are kept in storage, so they are still there after a reload."""
    await run_session(hass, init_integration, stove)
    await set_slot(hass, **{ATTR_DEVICE_ID: device_id(device_registry, init_integration)}, slot=1, weekdays=[])
    stove.replies |= {"SETTIMES2,0,7,23,9,30,0,3": b"OK", "GETPARAM2,0": b"255,255,255,255,0,3"}
    await run_session(hass, init_integration, stove)

    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done()
    await run_session(hass, init_integration, stove)

    assert hass.states.get(f"time.{PREFIX}_schedule_slot_1_1_start_time").state == "07:23:00"


async def test_clear_forgets_the_times(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any, device_registry: dr.DeviceRegistry
) -> None:
    """Clear slot drops the times too, so the slot has to be set up again."""
    await run_session(hass, init_integration, stove)
    stove_device = device_id(device_registry, init_integration)

    await set_slot(hass, **{ATTR_DEVICE_ID: stove_device}, slot=1, clear=True)

    assert hass.states.get(f"time.{PREFIX}_schedule_slot_1_1_start_time").state == "unknown"
    with pytest.raises(ServiceValidationError):
        await set_slot(hass, **{ATTR_DEVICE_ID: stove_device}, slot=1, weekdays=["mon"])


@pytest.mark.parametrize(
    ("data", "error"),
    [
        pytest.param({"slot": 5, "start": "06:00"}, "schedule_slot_incomplete", id="unused-slot-needs-all"),
        pytest.param({"slot": 1, "start": "10:00"}, "schedule_end_before_start", id="end-before-start"),
    ],
)
async def test_action_rejects_invalid_slots(
    hass: HomeAssistant,
    init_integration: MockConfigEntry,
    stove: Any,
    device_registry: dr.DeviceRegistry,
    data: dict[str, Any],
    error: str,
) -> None:
    """An incomplete or impossible slot is refused with a reason, and nothing is queued."""
    await run_session(hass, init_integration, stove)

    with pytest.raises(ServiceValidationError) as exc_info:
        await set_slot(hass, **{ATTR_DEVICE_ID: device_id(device_registry, init_integration)}, **data)

    assert exc_info.value.translation_key == error
    assert init_integration.runtime_data.coordinator.server.pending_schedule == {}


async def test_action_before_the_schedule_was_read(
    hass: HomeAssistant, init_integration: MockConfigEntry, device_registry: dr.DeviceRegistry
) -> None:
    """Without a read slot there is nothing to keep, so the change is refused."""
    with pytest.raises(ServiceValidationError) as exc_info:
        await set_slot(hass, **{ATTR_DEVICE_ID: device_id(device_registry, init_integration)}, slot=1, start="06:00")

    assert exc_info.value.translation_key == "schedule_not_read"


async def test_schedule_edit_blocked_on_untested_firmware(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any
) -> None:
    """On untested firmware schedule changes are refused like every other write."""
    stove.replies["VERSION"] = b"LHBGR,UI,HW4.0.0,SW9.9.9"
    await run_session(hass, init_integration, stove)

    with pytest.raises(ServiceValidationError) as exc_info:
        await hass.services.async_call(
            "time",
            "set_value",
            {ATTR_ENTITY_ID: f"time.{PREFIX}_schedule_slot_1_1_start_time", "time": "06:45"},
            blocking=True,
        )

    assert exc_info.value.translation_key == "untested_firmware"


async def test_weekday_switches_show_and_change_the_days(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any
) -> None:
    """Each slot has a switch per weekday; turning one on writes the slot with that day added."""
    await run_session(hass, init_integration, stove)

    assert hass.states.get(f"switch.{PREFIX}_schedule_slot_1_3_monday").state == "on"
    assert hass.states.get(f"switch.{PREFIX}_schedule_slot_1_5_wednesday").state == "off"

    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: f"switch.{PREFIX}_schedule_slot_1_5_wednesday"}, blocking=True
    )
    wednesday = hass.states.get(f"switch.{PREFIX}_schedule_slot_1_5_wednesday")
    assert wednesday.state == "on"
    assert wednesday.attributes["pending_write"] is True

    stove.received.clear()
    stove.replies |= {"SETTIMES2,0,7,23,9,30,127,3": b"OK", "GETPARAM2,0": b"7,23,9,30,127,3"}
    await run_session(hass, init_integration, stove)

    assert stove.received[1] == "SETTIMES2,0,7,23,9,30,127,3"
    assert hass.states.get(f"switch.{PREFIX}_schedule_slot_1_5_wednesday").attributes["pending_write"] is False


async def test_turning_off_every_weekday_keeps_the_times(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any
) -> None:
    """Switching off the last weekday turns the slot off; switching one on again brings back its times."""
    await run_session(hass, init_integration, stove)
    await set_slot(hass, device_id=device_id(dr.async_get(hass), init_integration), slot=1, weekdays=["mon"])

    await hass.services.async_call(
        "switch", "turn_off", {ATTR_ENTITY_ID: f"switch.{PREFIX}_schedule_slot_1_3_monday"}, blocking=True
    )
    assert init_integration.runtime_data.coordinator.server.pending_schedule == {0: "7,23,9,30,0,3"}
    assert hass.states.get(f"time.{PREFIX}_schedule_slot_1_1_start_time").state == "07:23:00"

    await hass.services.async_call(
        "switch", "turn_on", {ATTR_ENTITY_ID: f"switch.{PREFIX}_schedule_slot_1_7_friday"}, blocking=True
    )
    assert init_integration.runtime_data.coordinator.server.pending_schedule == {0: "7,23,9,30,16,3"}


async def test_weekday_on_a_slot_without_times_is_refused(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any
) -> None:
    """A slot that has no times cannot get a weekday."""
    await run_session(hass, init_integration, stove)

    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "switch", "turn_on", {ATTR_ENTITY_ID: f"switch.{PREFIX}_schedule_slot_5_3_monday"}, blocking=True
        )
