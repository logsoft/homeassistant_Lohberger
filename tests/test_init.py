"""Setup, entities and writes, driven by a fake stove over a real TCP connection."""

import asyncio
from typing import Any

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lohberger_stove.const import CONF_DATAPOINTS, DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import ATTR_ENTITY_ID, STATE_OFF, STATE_ON, STATE_UNAVAILABLE, STATE_UNKNOWN
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er, issue_registry as ir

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


async def test_entities_unavailable_until_stove_connects(
    hass: HomeAssistant, init_integration: MockConfigEntry
) -> None:
    """Before the first session there are no values to show."""
    assert init_integration.state is ConfigEntryState.LOADED
    assert hass.states.get(f"sensor.{PREFIX}_tempkessel").state == STATE_UNAVAILABLE


async def test_session_updates_entities(hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any) -> None:
    """Values from a session are scaled, compared with on/off values and mapped to labels."""
    await run_session(hass, init_integration, stove)

    assert hass.states.get(f"sensor.{PREFIX}_tempkessel").state == "65.5"
    assert hass.states.get(f"sensor.{PREFIX}_error").state == "0"
    assert hass.states.get(f"binary_sensor.{PREFIX}_tuerzu").state == STATE_ON
    # One parameter, two binary sensors with different on values.
    assert hass.states.get(f"binary_sensor.{PREFIX}_rostcmdauf").state == STATE_ON
    # 8000 is neither its on (7000) nor its off (6000) value.
    assert hass.states.get(f"binary_sensor.{PREFIX}_rostcmdzu").state == STATE_UNKNOWN
    assert hass.states.get(f"switch.{PREFIX}_power").state == STATE_OFF
    power_setting = hass.states.get(f"number.{PREFIX}_power_setting")
    assert power_setting.state == "6.0"
    # Stored as 1-10; only the allowed 5-10 is offered.
    assert (power_setting.attributes["min"], power_setting.attributes["max"]) == (5, 10)
    assert hass.states.get(f"select.{PREFIX}_mode").state == "Eco"
    assert stove.received.count("GETPARAM4113") == 1


async def test_schedule_slots(hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any) -> None:
    """Each schedule slot shows its time range with the days as bits; unused slots show off."""
    await run_session(hass, init_integration, stove)

    slot = hass.states.get(f"sensor.{PREFIX}_schedule_slot_1")
    assert slot.state == "07:23–09:30"
    assert slot.attributes["start"] == "07:23"
    assert slot.attributes["end"] == "09:30"
    assert slot.attributes["days"] == "1101111"
    assert slot.attributes["days_mask"] == 123
    assert slot.attributes["mode"] == 3
    assert hass.states.get(f"sensor.{PREFIX}_schedule_slot_2").state == "13:00–16:30"
    assert hass.states.get(f"sensor.{PREFIX}_schedule_slot_5").state == "off"
    assert hass.states.get(f"sensor.{PREFIX}_schedule_slot_6").state == "off"


async def test_device_gets_firmware_version(hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any) -> None:
    """The VERSION reply becomes the device's firmware version; the device is a Lohberger Aquainsert+P."""
    await run_session(hass, init_integration, stove)

    device = dr.async_get(hass).async_get_device_by_identifier(
        (DOMAIN, init_integration.entry_id), init_integration.entry_id
    )
    assert device is not None
    assert device.sw_version == "2.0.99"
    assert device.hw_version == "4.0.0"
    assert device.manufacturer == "Lohberger"
    assert device.model == "Aquainsert+P"


async def test_writes_are_queued_until_next_session(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any
) -> None:
    """Switch and number queue SETPARAM; the next session sends them."""
    await run_session(hass, init_integration, stove)

    await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: f"switch.{PREFIX}_power"}, blocking=True)
    await hass.services.async_call(
        "number", "set_value", {ATTR_ENTITY_ID: f"number.{PREFIX}_power_setting", "value": 7}, blocking=True
    )

    switch = hass.states.get(f"switch.{PREFIX}_power")
    assert switch.state == STATE_ON
    assert switch.attributes["pending_write"] is True
    assert hass.states.get(f"sensor.{PREFIX}_pending_writes").state == "2"

    stove.received.clear()
    stove.replies |= {
        "SETPARAM4096=1": b"OK",
        "SETPARAM51=7": b"OK",
        "GETPARAM4096": b"1",
        "GETPARAM51": b"7",
    }
    await run_session(hass, init_integration, stove)

    assert stove.received[1:3] == ["SETPARAM4096=1", "SETPARAM51=7"]
    switch = hass.states.get(f"switch.{PREFIX}_power")
    assert switch.state == STATE_ON
    assert switch.attributes["pending_write"] is False
    assert hass.states.get(f"number.{PREFIX}_power_setting").state == "7.0"
    assert hass.states.get(f"sensor.{PREFIX}_pending_writes").state == "0"


async def test_select_and_button_write_allowed_params(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any
) -> None:
    """Select and button also write, on the two writable parameters."""
    await run_session(hass, init_integration, stove)

    await hass.services.async_call(
        "select", "select_option", {ATTR_ENTITY_ID: f"select.{PREFIX}_mode", "option": "Comfort"}, blocking=True
    )
    await hass.services.async_call("button", "press", {ATTR_ENTITY_ID: f"button.{PREFIX}_start"}, blocking=True)

    stove.received.clear()
    stove.replies |= {"SETPARAM51=8": b"OK", "SETPARAM4096=1": b"OK", "GETPARAM51": b"8"}
    await run_session(hass, init_integration, stove)

    assert stove.received[1:3] == ["SETPARAM51=8", "SETPARAM4096=1"]
    assert hass.states.get(f"select.{PREFIX}_mode").state == "Comfort"


async def test_untested_firmware_warns_and_blocks_writes(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any
) -> None:
    """Other firmware raises a repair warning and refuses writes; values are still read."""
    stove.replies["VERSION"] = b"LHBGR,UI,HW4.0.0,SW9.9.9"
    await run_session(hass, init_integration, stove)

    issue_id = f"untested_firmware_{init_integration.entry_id}"
    issue = ir.async_get(hass).async_get_issue(DOMAIN, issue_id)
    assert issue is not None
    assert issue.translation_placeholders == {"firmware": "LHBGR,UI,HW4.0.0,SW9.9.9", "tested": "2.0.99"}
    assert hass.states.get(f"sensor.{PREFIX}_tempkessel").state == "65.5"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call("switch", "turn_on", {ATTR_ENTITY_ID: f"switch.{PREFIX}_power"}, blocking=True)

    stove.replies["VERSION"] = b"LHBGR,UI,HW4.0.0,SW2.0.99"
    await run_session(hass, init_integration, stove)

    assert ir.async_get(hass).async_get_issue(DOMAIN, issue_id) is None


async def test_tested_firmware_raises_no_warning(
    hass: HomeAssistant, init_integration: MockConfigEntry, stove: Any
) -> None:
    """The recorded firmware gets no repair warning."""
    await run_session(hass, init_integration, stove)

    assert ir.async_get(hass).async_get_issue(DOMAIN, f"untested_firmware_{init_integration.entry_id}") is None


async def test_unload_releases_the_port(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """After unloading, the entry can be set up again on the same port."""
    assert await hass.config_entries.async_unload(init_integration.entry_id)
    assert init_integration.state is ConfigEntryState.NOT_LOADED

    assert await hass.config_entries.async_setup(init_integration.entry_id)
    assert init_integration.state is ConfigEntryState.LOADED


async def test_port_in_use_retries_setup(hass: HomeAssistant, config_entry: MockConfigEntry, port: int) -> None:
    """A port that is taken puts the entry into setup retry instead of failing for good."""
    blocker = await asyncio.start_server(lambda _r, w: w.close(), "127.0.0.1", port)
    try:
        config_entry.add_to_hass(hass)
        await hass.config_entries.async_setup(config_entry.entry_id)
        await hass.async_block_till_done()
        assert config_entry.state is ConfigEntryState.SETUP_RETRY
    finally:
        blocker.close()
        await blocker.wait_closed()


async def test_removed_datapoint_removes_entity(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Deleting a datapoint in the options removes its entity; changing a type replaces it."""
    registry = er.async_get(hass)
    assert registry.async_get(f"sensor.{PREFIX}_error") is not None

    datapoints = [dp for dp in init_integration.options[CONF_DATAPOINTS] if dp["id"] != "p4100_Error"]
    datapoints = [{**dp, "type": "sensor"} if dp["id"] == "p4105_TuerZu" else dp for dp in datapoints]
    hass.config_entries.async_update_entry(
        init_integration, options={**init_integration.options, CONF_DATAPOINTS: datapoints}
    )
    await hass.config_entries.async_reload(init_integration.entry_id)
    await hass.async_block_till_done()

    assert registry.async_get(f"sensor.{PREFIX}_error") is None
    assert registry.async_get(f"binary_sensor.{PREFIX}_tuerzu") is None
    assert registry.async_get(f"sensor.{PREFIX}_tuerzu") is not None


async def test_schedule_slots_are_sub_devices(
    hass: HomeAssistant, init_integration: MockConfigEntry, entity_registry: er.EntityRegistry
) -> None:
    """Each schedule slot is a sub-device of the stove that holds the slot's sensor, times and weekdays."""
    device_registry = dr.async_get(hass)
    stove = device_registry.async_get_device_by_identifier(
        (DOMAIN, init_integration.entry_id), init_integration.entry_id
    )
    slot = device_registry.async_get_child_device_by_identifier(
        (DOMAIN, f"{init_integration.entry_id}_schedule_slot_1"), init_integration.entry_id
    )
    assert stove is not None
    assert slot is not None
    assert slot.parent_device_id == stove.id
    assert slot.name == "Schedule slot 1"

    names = sorted(
        entry.original_name or ""
        for entry in er.async_entries_for_device(entity_registry, slot.id)
        if entry.domain in ("time", "switch")
    )
    assert names == [
        "1 Start time",
        "2 End time",
        "3 Monday",
        "4 Tuesday",
        "5 Wednesday",
        "6 Thursday",
        "7 Friday",
        "8 Saturday",
        "9 Sunday",
    ]
    assert hass.states.get(f"sensor.{PREFIX}_schedule_slot_1").attributes["friendly_name"] == "Schedule slot 1"
