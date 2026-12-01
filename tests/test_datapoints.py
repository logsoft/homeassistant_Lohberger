"""The datapoint model and the default datapoints."""

import pytest

from custom_components.lohberger_stove.utils.datapoints import (
    Datapoint,
    DatapointError,
    DatapointType,
    is_write_allowed,
    load_datapoints,
    parse_raw_value,
    parse_select_options,
)
from custom_components.lohberger_stove.utils.defaults import DEFAULT_DATAPOINTS


@pytest.mark.unit
def test_defaults_are_valid_and_complete() -> None:
    """Every default datapoint is valid."""
    datapoints = load_datapoints(DEFAULT_DATAPOINTS)

    assert len(datapoints) == len(DEFAULT_DATAPOINTS) == 56
    by_id = {dp.id: dp for dp in datapoints}
    assert by_id["p4101_TempKessel"].scale == 4
    assert by_id["p4096_ON-OFF"].type is DatapointType.SWITCH
    assert (by_id["p51_powersetting"].min_value, by_id["p51_powersetting"].max_value) == (5, 10)
    assert by_id["p4113_RostCmdAuf"].on_value == 8000
    assert by_id["p4113_RostCmdZu"].on_value == 7000


@pytest.mark.unit
def test_round_trip_keeps_only_non_defaults() -> None:
    """The stored form leaves out defaults and loads back to the same datapoint."""
    datapoint = Datapoint(id="p51", name="Mode", param=51, type=DatapointType.SELECT, options={5: "Low", 8: "High"})

    stored = datapoint.to_dict()

    assert stored == {"id": "p51", "name": "Mode", "param": 51, "type": "select", "options": {"5": "Low", "8": "High"}}
    assert Datapoint.from_dict(stored) == datapoint


@pytest.mark.unit
def test_scaling() -> None:
    """Raw values are divided and rounded for display, multiplied and rounded for writes."""
    datapoint = Datapoint(id="t", name="t", param=1, scale=4, precision=1)

    assert datapoint.raw_to_number(262) == 65.5
    assert datapoint.raw_to_number("text") is None
    assert datapoint.number_to_raw(65.5) == 262


@pytest.mark.unit
@pytest.mark.parametrize(
    ("data", "error"),
    [
        ({"id": "bad id", "name": "x", "param": 1}, "invalid_id"),
        ({"id": "k", "name": "x", "param": -1}, "invalid_param"),
        ({"id": "k", "name": "x", "param": 1, "scale": 0}, "invalid_scale"),
        ({"id": "k", "name": "x", "param": 4096, "type": "switch", "on_value": 1, "off_value": 1}, "on_equals_off"),
        ({"id": "k", "name": "x", "param": 51, "type": "number", "min_value": 5, "max_value": 1}, "invalid_range"),
        ({"id": "k", "name": "x", "param": 51, "type": "select"}, "invalid_options"),
        pytest.param({"id": "k", "name": "x", "param": 1, "type": "switch"}, "param_read_only", id="switch"),
        pytest.param({"id": "k", "name": "x", "param": 52, "type": "number"}, "param_read_only", id="number"),
        pytest.param(
            {"id": "k", "name": "x", "param": 60, "type": "select", "options": {"0": "Off"}},
            "param_read_only",
            id="select",
        ),
        pytest.param({"id": "k", "name": "x", "param": 70, "type": "button"}, "param_read_only", id="button"),
        pytest.param(
            {"id": "k", "name": "x", "param": 4096, "type": "switch", "on_value": 7000, "off_value": 6000},
            "write_value_not_allowed",
            id="switch-values",
        ),
        pytest.param(
            {"id": "k", "name": "x", "param": 51, "type": "number", "min_value": 1, "max_value": 4},
            "write_value_not_allowed",
            id="number-outside",
        ),
        pytest.param(
            {"id": "k", "name": "x", "param": 51, "type": "number", "min_value": 1, "max_value": 10, "scale": 10},
            "write_value_not_allowed",
            id="number-scaled",
        ),
        pytest.param(
            {"id": "k", "name": "x", "param": 51, "type": "select", "options": {"0": "Off", "5": "Mid"}},
            "write_value_not_allowed",
            id="select-option",
        ),
        pytest.param(
            {"id": "k", "name": "x", "param": 4096, "type": "button", "press_value": 2},
            "write_value_not_allowed",
            id="button-value",
        ),
        ({"id": "k", "name": "x"}, "invalid_datapoint"),
    ],
)
def test_invalid_datapoints(data: dict, error: str) -> None:
    """Each invalid combination names its problem."""
    with pytest.raises(DatapointError, match=error):
        Datapoint.from_dict(data)


@pytest.mark.unit
def test_read_types_accept_any_parameter() -> None:
    """Sensors and binary sensors never write, so every parameter can be read."""
    assert Datapoint.from_dict({"id": "k", "name": "x", "param": 52, "type": "sensor"}).param == 52
    assert Datapoint.from_dict({"id": "k", "name": "x", "param": 1, "type": "binary_sensor"}).param == 1


@pytest.mark.unit
@pytest.mark.parametrize(
    ("param", "value", "allowed"),
    [
        pytest.param(4096, 0, True, id="off"),
        pytest.param(4096, 1, True, id="on"),
        pytest.param(4096, 2, False, id="on-off-out-of-range"),
        pytest.param(51, 5, True, id="power-min"),
        pytest.param(51, 10, True, id="power-max"),
        pytest.param(51, 4, False, id="power-below"),
        pytest.param(51, 11, False, id="power-above"),
        pytest.param(52, 1, False, id="read-only-param"),
    ],
)
def test_write_allowlist(param: int, value: int, allowed: bool) -> None:
    """Only on/off and the power setting, within their ranges, may be written."""
    assert is_write_allowed(param, value) is allowed


@pytest.mark.unit
@pytest.mark.parametrize(
    ("min_value", "max_value", "expected"),
    [
        pytest.param(1, 10, (5, 10), id="stored-wider"),
        pytest.param(6, 8, (6, 8), id="inside"),
        pytest.param(1, 20, (5, 10), id="both-sides"),
    ],
)
def test_number_range_is_narrowed_to_allowlist(min_value: float, max_value: float, expected: tuple) -> None:
    """A stored range wider than the allowlist stays usable and only offers the allowed part."""
    datapoint = Datapoint.from_dict(
        {"id": "k", "name": "x", "param": 51, "type": "number", "min_value": min_value, "max_value": max_value}
    )

    assert datapoint.allowed_number_range() == expected


@pytest.mark.unit
def test_writable_datapoint_on_read_only_param_is_dropped() -> None:
    """A stored write datapoint for any other parameter is not loaded, so it never becomes an entity."""
    loaded = load_datapoints(
        [
            {"id": "a", "name": "a", "param": 51, "type": "number", "min_value": 1, "max_value": 10},
            {"id": "b", "name": "b", "param": 200, "type": "switch"},
        ]
    )

    assert [dp.id for dp in loaded] == ["a"]


@pytest.mark.unit
def test_select_options() -> None:
    """Options parse from lines or commas; malformed input is rejected."""
    assert parse_select_options("0=Off\n1 = On, 2=Auto") == {0: "Off", 1: "On", 2: "Auto"}
    for bad in ("Off", "x=Off", "0=Off\n1=Off"):
        with pytest.raises(DatapointError):
            parse_select_options(bad)


@pytest.mark.unit
def test_invalid_and_duplicate_datapoints_are_dropped() -> None:
    """Loading skips broken entries instead of failing the whole entry."""
    loaded = load_datapoints(
        [{"id": "a", "name": "a", "param": 1}, {"id": "a", "name": "b", "param": 2}, {"id": "!", "param": 3}]
    )

    assert [dp.id for dp in loaded] == ["a"]


@pytest.mark.unit
def test_parse_raw_value() -> None:
    """Replies become int, float or text."""
    assert parse_raw_value(" 42 ") == 42
    assert parse_raw_value("1.5") == 1.5
    assert parse_raw_value("ABC") == "ABC"
