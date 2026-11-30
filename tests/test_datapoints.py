"""The datapoint model and the default datapoints."""

import pytest

from custom_components.lohberger_stove.utils.datapoints import (
    Datapoint,
    DatapointError,
    DatapointType,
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
    assert (by_id["p51_powersetting"].min_value, by_id["p51_powersetting"].max_value) == (1, 10)
    assert by_id["p4113_RostCmdAuf"].on_value == 8000
    assert by_id["p4113_RostCmdZu"].on_value == 7000


@pytest.mark.unit
def test_round_trip_keeps_only_non_defaults() -> None:
    """The stored form leaves out defaults and loads back to the same datapoint."""
    datapoint = Datapoint(id="p60", name="Mode", param=60, type=DatapointType.SELECT, options={0: "Off", 1: "On"})

    stored = datapoint.to_dict()

    assert stored == {"id": "p60", "name": "Mode", "param": 60, "type": "select", "options": {"0": "Off", "1": "On"}}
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
        ({"id": "k", "name": "x", "param": 1, "type": "switch", "on_value": 1, "off_value": 1}, "on_equals_off"),
        ({"id": "k", "name": "x", "param": 1, "type": "number", "min_value": 5, "max_value": 1}, "invalid_range"),
        ({"id": "k", "name": "x", "param": 1, "type": "select"}, "invalid_options"),
        ({"id": "k", "name": "x"}, "invalid_datapoint"),
    ],
)
def test_invalid_datapoints(data: dict, error: str) -> None:
    """Each invalid combination names its problem."""
    with pytest.raises(DatapointError, match=error):
        Datapoint.from_dict(data)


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
