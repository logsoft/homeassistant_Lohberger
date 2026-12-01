"""Shared fixtures for the lohberger_stove tests."""

import asyncio
from collections.abc import Callable, Generator
import logging
import socket

import pytest
from pytest_homeassistant.common import MockConfigEntry

from custom_components.lohberger_stove.const import (
    CONF_AVAILABILITY_TIMEOUT,
    CONF_COMMAND_DELAY,
    CONF_DATAPOINTS,
    CONF_READ_TIMEOUT,
    DOMAIN,
)
from homeassistant.const import CONF_HOST, CONF_PORT
from homeassistant.core import HomeAssistant

HOST = "127.0.0.1"

TEST_DATAPOINTS = [
    {
        "id": "p4101_TempKessel",
        "name": "TempKessel",
        "param": 4101,
        "type": "sensor",
        "unit": "°C",
        "device_class": "temperature",
        "state_class": "measurement",
        "scale": 4.0,
        "precision": 1,
    },
    {"id": "p4100_Error", "name": "Error", "param": 4100, "type": "sensor"},
    {
        "id": "p4105_TuerZu",
        "name": "TuerZu",
        "param": 4105,
        "type": "binary_sensor",
        "on_value": 7000,
        "off_value": 6000,
    },
    {
        "id": "p4113_RostCmdAuf",
        "name": "RostCmdAuf",
        "param": 4113,
        "type": "binary_sensor",
        "on_value": 8000,
        "off_value": 6000,
    },
    {
        "id": "p4113_RostCmdZu",
        "name": "RostCmdZu",
        "param": 4113,
        "type": "binary_sensor",
        "on_value": 7000,
        "off_value": 6000,
    },
    {"id": "p4096_ON-OFF", "name": "Power", "param": 4096, "type": "switch", "on_value": 1, "off_value": 0},
    {
        "id": "p51_powersetting",
        "name": "Power setting",
        "param": 51,
        "type": "number",
        "min_value": 1.0,
        "max_value": 10.0,
    },
    {
        "id": "p51_mode",
        "name": "Mode",
        "param": 51,
        "type": "select",
        "options": {"5": "Low", "6": "Eco", "8": "Comfort"},
    },
    {"id": "p4096_start", "name": "Start", "param": 4096, "type": "button", "press_value": 1},
]


def free_port() -> int:
    """
    Return a TCP port that is free right now on the loopback interface.

    Returns:
        The port number.

    """
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


class FakeStove:
    """
    A stove that connects to the integration and answers its commands.

    `replies` maps a command to the bytes sent back; a missing GETPARAM gets no reply at all.
    """

    def __init__(self, port: int, replies: dict[str, bytes | Callable[[], bytes]] | None = None) -> None:
        """Remember where to connect and what to answer."""
        self.port = port
        self.replies: dict[str, bytes | Callable[[], bytes]] = replies or {}
        self.received: list[str] = []

    async def session(
        self, *, split: bool = False, hang_up_after: int | None = None, slow: dict[str, float] | None = None
    ) -> None:
        """
        Run one session until the server says BYE or closes the connection.

        Args:
            split: Send every reply in two TCP writes, to test reply framing.
            hang_up_after: Close the connection after this many commands.
            slow: Seconds to wait before answering these commands.

        """
        reader, writer = await asyncio.open_connection(HOST, self.port)
        try:
            while True:
                data = await asyncio.wait_for(reader.read(256), timeout=5)
                if not data:
                    return
                command = data.decode()
                self.received.append(command)
                if hang_up_after is not None and len(self.received) >= hang_up_after:
                    return
                reply = self.replies.get(command)
                if callable(reply):
                    reply = reply()
                if command == "BYE":
                    writer.write(b"BYE")
                    await writer.drain()
                    return
                if reply is None:
                    continue
                if slow and command in slow:
                    await asyncio.sleep(slow[command])
                if split and len(reply) > 1:
                    writer.write(reply[:1])
                    await writer.drain()
                    await asyncio.sleep(0.02)
                    writer.write(reply[1:])
                else:
                    writer.write(reply)
                await writer.drain()
        finally:
            writer.close()
            await writer.wait_closed()


DEFAULT_REPLIES: dict[str, bytes | Callable[[], bytes]] = {
    "VERSION": b"LHBGR,UI,HW4.0.0,SW2.0.99",
    "GETPARAM4101": b"262",
    "GETPARAM4100": b"0",
    "GETPARAM4105": b"7000",
    "GETPARAM4113": b"8000",
    "GETPARAM4096": b"0",
    "GETPARAM51": b"6",
    "GETPARAM2,0": b"7,23,9,30,123,3",
    "GETPARAM2,1": b"13,0,16,30,127,3",
    "GETPARAM2,2": b"19,0,21,30,127,3",
    "GETPARAM2,3": b"2,0,4,30,127,3",
    "GETPARAM2,4": b"255,255,255,255,0,3",
    "GETPARAM2,5": b"255,255,255,255,0,255",
}


@pytest.fixture(autouse=True)
def fail_on_deprecation_report(caplog: pytest.LogCaptureFixture) -> Generator[None]:
    """Fail a test when Home Assistant logs a deprecation this integration caused."""
    yield
    reports = [
        message
        for record in [*caplog.get_records("setup"), *caplog.get_records("call")]
        if record.levelno >= logging.WARNING
        and DOMAIN in (message := record.getMessage())
        and message.startswith(("Detected that custom integration", "The deprecated"))
    ]
    assert not reports, "\n".join(reports)


@pytest.fixture(autouse=True)
def allow_loopback_sockets(socket_enabled: None) -> None:
    """Let tests open real TCP sockets: the stove protocol is tested end to end over the loopback interface."""


@pytest.fixture
def port() -> int:
    """
    Return a free port for the integration to listen on.

    Returns:
        The port number.

    """
    return free_port()


@pytest.fixture
def config_entry(port: int) -> MockConfigEntry:
    """
    Return a config entry listening on the loopback interface with the test datapoints.

    Returns:
        The config entry, not yet added.

    """
    return MockConfigEntry(
        domain=DOMAIN,
        title="Lohberger Pellet Stove",
        data={CONF_HOST: HOST, CONF_PORT: port},
        options={
            CONF_DATAPOINTS: TEST_DATAPOINTS,
            CONF_AVAILABILITY_TIMEOUT: 10,
            CONF_READ_TIMEOUT: 0.5,
            CONF_COMMAND_DELAY: 0,
        },
    )


@pytest.fixture
async def init_integration(hass: HomeAssistant, config_entry: MockConfigEntry) -> MockConfigEntry:
    """
    Set up the integration from a config entry.

    Returns:
        The config entry, now loaded.

    """
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry


@pytest.fixture
def get_free_port() -> Callable[[], int]:
    """
    Return a function that finds another free port.

    Returns:
        The port finder.

    """
    return free_port


@pytest.fixture
def make_stove() -> Callable[..., FakeStove]:
    """
    Return a factory for fake stoves that answer the default replies, plus any overrides.

    Returns:
        The factory, called as make_stove(port, **{command: reply}).

    """

    def factory(port: int, **overrides: bytes) -> FakeStove:
        return FakeStove(port, {**DEFAULT_REPLIES, **overrides})

    return factory


@pytest.fixture
def stove(port: int) -> FakeStove:
    """
    Return a fake stove answering the default replies.

    Returns:
        The fake stove.

    """
    return FakeStove(port, dict(DEFAULT_REPLIES))
