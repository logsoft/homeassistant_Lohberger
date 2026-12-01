"""
The stove's VERSION reply, e.g. `LHBGR,UI,HW4.0.0,SW2.0.96`.

Writes are only sent to firmware the protocol was checked against, listed in `TESTED_FIRMWARE`.
"""

from dataclasses import dataclass

from custom_components.lohberger_stove.const import TESTED_FIRMWARE


@dataclass(frozen=True, slots=True)
class StoveFirmware:
    """Hardware and software version taken from a VERSION reply."""

    raw: str
    hardware: str | None
    software: str | None

    @property
    def tested(self) -> bool:
        """Whether this software version is one the protocol was checked against."""
        return self.software in TESTED_FIRMWARE


def parse_firmware(raw: str) -> StoveFirmware:
    """
    Split a VERSION reply into its hardware (`HW…`) and software (`SW…`) parts.

    Returns:
        The firmware; a part the reply lacks is None.

    """
    parts = [part.strip() for part in raw.split(",")]
    hardware = next((part[2:] for part in parts if part.upper().startswith("HW")), None)
    software = next((part[2:] for part in parts if part.upper().startswith("SW")), None)
    return StoveFirmware(raw=raw, hardware=hardware or None, software=software or None)
