"""Setup, reconfigure and the datapoint editor in the options flow."""

import asyncio
from collections.abc import Callable

from pytest_homeassistant.common import MockConfigEntry

from custom_components.lohberger_stove.const import CONF_DATAPOINTS, CONF_READ_TIMEOUT, DOMAIN
from custom_components.lohberger_stove.utils.defaults import DEFAULT_DATAPOINTS
from homeassistant.config_entries import SOURCE_USER
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

HOST = "127.0.0.1"


async def test_user_flow_creates_entry_with_defaults(hass: HomeAssistant, port: int) -> None:
    """The entry listens where the user said and starts with the default datapoints."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: HOST, CONF_PORT: port})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_HOST: HOST, CONF_PORT: port}
    assert result["result"].options[CONF_DATAPOINTS] == DEFAULT_DATAPOINTS


async def test_user_flow_port_in_use(hass: HomeAssistant, port: int) -> None:
    """A port another program holds is reported on the form."""
    blocker = await asyncio.start_server(lambda _r, w: w.close(), HOST, port)
    try:
        result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: HOST, CONF_PORT: port})
    finally:
        blocker.close()
        await blocker.wait_closed()

    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": "cannot_listen"}


async def test_user_flow_same_port_aborts(hass: HomeAssistant, init_integration: MockConfigEntry, port: int) -> None:
    """Two entries cannot listen on the same port."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: HOST, CONF_PORT: port})

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reconfigure_moves_the_port(
    hass: HomeAssistant, init_integration: MockConfigEntry, get_free_port: Callable[[], int]
) -> None:
    """Reconfigure changes the listening port and reloads the entry."""
    new_port = get_free_port()
    result = await init_integration.start_reconfigure_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_HOST: HOST, CONF_PORT: new_port})
    await hass.async_block_till_done()

    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reconfigure_successful"
    assert init_integration.data[CONF_PORT] == new_port


async def _menu(hass: HomeAssistant, flow_id: str, option: str) -> dict:
    return await hass.config_entries.options.async_configure(flow_id, {"next_step_id": option})


async def test_options_add_edit_remove_save(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Datapoints are added, edited and removed in a working copy that is stored on save."""
    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    assert result["type"] is FlowResultType.MENU
    flow_id = result["flow_id"]

    result = await _menu(hass, flow_id, "add_datapoint")
    result = await hass.config_entries.options.async_configure(
        flow_id, {"id": "p4205_PelletRest", "name": "Pellets left", "param": 4205, "type": "sensor"}
    )
    assert result["step_id"] == "datapoint_details"
    result = await hass.config_entries.options.async_configure(
        flow_id, {"unit": "%", "state_class": "measurement", "enabled_default": True}
    )
    assert result["type"] is FlowResultType.MENU

    result = await _menu(hass, flow_id, "edit_datapoint")
    result = await hass.config_entries.options.async_configure(flow_id, {"id": "p51_powersetting"})
    assert result["step_id"] == "datapoint_basics"
    result = await hass.config_entries.options.async_configure(
        flow_id, {"name": "Power level", "param": 51, "type": "number"}
    )
    result = await hass.config_entries.options.async_configure(
        flow_id, {"min_value": 6, "max_value": 10, "step": 1, "enabled_default": True}
    )
    assert result["type"] is FlowResultType.MENU

    result = await _menu(hass, flow_id, "remove_datapoint")
    result = await hass.config_entries.options.async_configure(flow_id, {"ids": ["p4100_Error"]})

    result = await _menu(hass, flow_id, "settings")
    result = await hass.config_entries.options.async_configure(
        flow_id, {"availability_timeout": 15, "read_timeout": 2, "command_delay": 20}
    )

    result = await _menu(hass, flow_id, "save")
    await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY

    stored = {dp["id"]: dp for dp in init_integration.options[CONF_DATAPOINTS]}
    assert stored["p4205_PelletRest"] == {
        "id": "p4205_PelletRest",
        "name": "Pellets left",
        "param": 4205,
        "type": "sensor",
        "unit": "%",
        "state_class": "measurement",
    }
    assert stored["p51_powersetting"]["name"] == "Power level"
    assert stored["p51_powersetting"]["min_value"] == 6
    assert "p4100_Error" not in stored
    assert init_integration.options[CONF_READ_TIMEOUT] == 2
    assert hass.states.get("sensor.lohberger_pellet_stove_pellets_left") is not None
    assert hass.states.get("sensor.lohberger_pellet_stove_error") is None


async def test_options_validation_errors(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Duplicate IDs and invalid details are reported on the form instead of being stored."""
    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    flow_id = result["flow_id"]

    result = await _menu(hass, flow_id, "add_datapoint")
    result = await hass.config_entries.options.async_configure(
        flow_id, {"id": "p4100_Error", "name": "x", "param": 1, "type": "sensor"}
    )
    assert result["errors"] == {"id": "duplicate_id"}

    result = await hass.config_entries.options.async_configure(
        flow_id, {"id": "p80", "name": "Mode 2", "param": 80, "type": "select"}
    )
    assert result["errors"] == {"param": "param_read_only"}

    result = await hass.config_entries.options.async_configure(
        flow_id, {"id": "p51_mode2", "name": "Mode 2", "param": 51, "type": "select"}
    )
    result = await hass.config_entries.options.async_configure(flow_id, {"options": "Off\nOn", "enabled_default": True})
    assert result["errors"] == {"base": "invalid_options"}

    result = await hass.config_entries.options.async_configure(
        flow_id, {"options": "0=Off\n1=On", "enabled_default": True}
    )
    assert result["errors"] == {"base": "write_value_not_allowed"}

    result = await hass.config_entries.options.async_configure(
        flow_id, {"options": "5=Low\n10=High", "enabled_default": True}
    )
    assert result["type"] is FlowResultType.MENU


async def test_options_reset_defaults(hass: HomeAssistant, init_integration: MockConfigEntry) -> None:
    """Reset replaces the datapoints with the defaults once confirmed."""
    result = await hass.config_entries.options.async_init(init_integration.entry_id)
    flow_id = result["flow_id"]

    result = await _menu(hass, flow_id, "reset_defaults")
    result = await hass.config_entries.options.async_configure(flow_id, {"confirm": True})
    result = await _menu(hass, flow_id, "save")
    await hass.async_block_till_done()

    assert len(init_integration.options[CONF_DATAPOINTS]) == len(DEFAULT_DATAPOINTS)
