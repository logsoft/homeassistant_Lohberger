"""Reading the firmware from the stove's VERSION reply."""

import pytest

from custom_components.lohberger_stove.utils.firmware import parse_firmware


@pytest.mark.unit
@pytest.mark.parametrize(
    ("raw", "hardware", "software", "tested"),
    [
        pytest.param("LHBGR,UI,HW4.0.0,SW2.0.99", "4.0.0", "2.0.99", True, id="tested"),
        pytest.param("LHBGR,UI,HW4.0.0,SW2.0.96", "4.0.0", "2.0.96", False, id="older-software"),
        pytest.param("LHBGR,UI,HW4.0.0,SW2.1.0", "4.0.0", "2.1.0", False, id="newer-software"),
        pytest.param("SOMETHING ELSE", None, None, False, id="unknown-format"),
        pytest.param("", None, None, False, id="empty"),
    ],
)
def test_parse_firmware(raw: str, hardware: str | None, software: str | None, tested: bool) -> None:
    """Hardware and software come from the HW and SW parts; only listed software counts as tested."""
    firmware = parse_firmware(raw)

    assert (firmware.hardware, firmware.software, firmware.tested) == (hardware, software, tested)
