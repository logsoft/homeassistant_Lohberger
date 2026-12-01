"""The TCP server: reply framing, timeouts, hang-ups and queued writes."""

import asyncio
from collections.abc import AsyncGenerator, Callable
from typing import Any

import pytest

from custom_components.lohberger_stove.api import (
    LohbergerStoveServer,
    LohbergerStoveSessionResult,
    LohbergerStoveWriteNotAllowedError,
)

HOST = "127.0.0.1"

PARAMS = [4101, 4100, 4105, 4113, 4113, 4096]


class Harness:
    """A server on a free port that collects its session results."""

    def __init__(
        self,
        port: int,
        make_stove: Callable[..., Any],
        params: list[int] | None = None,
        schedule_interval: float = 600,
    ) -> None:
        """Create the server without starting it."""
        self.port = port
        self._make_stove = make_stove
        self.results: list[LohbergerStoveSessionResult] = []
        self.server = LohbergerStoveServer(
            HOST,
            self.port,
            params=lambda: params or PARAMS,
            on_session=self.results.append,
            read_timeout=0.3,
            command_delay=0,
            session_timeout=10,
            schedule_interval=schedule_interval,
        )

    def stove(self, **overrides: bytes) -> Any:
        """
        Return a fake stove for this server.

        Returns:
            The fake stove.

        """
        return self._make_stove(self.port, **overrides)


@pytest.fixture
async def harness(port: int, make_stove: Callable[..., Any]) -> AsyncGenerator[Harness]:
    """
    Start a server and stop it after the test.

    Yields:
        The running harness.

    """
    harness = Harness(port, make_stove)
    await harness.server.async_start()
    yield harness
    await harness.server.async_stop()


async def test_session_reads_every_param_once(harness: Harness) -> None:
    """VERSION, each distinct GETPARAM once, then BYE."""
    stove = harness.stove()
    await stove.session()
    await asyncio.sleep(0.05)

    assert stove.received == [
        "VERSION",
        "GETPARAM4101",
        "GETPARAM4100",
        "GETPARAM4105",
        "GETPARAM4113",
        "GETPARAM4096",
        *(f"GETPARAM2,{slot}" for slot in range(6)),
        "BYE",
    ]
    (result,) = harness.results
    assert result.version == "LHBGR,UI,HW4.0.0,SW2.0.99"
    assert result.values == {4101: 262, 4100: 0, 4105: 7000, 4113: 8000, 4096: 0}
    assert result.schedule[0] == "7,23,9,30,123,3"
    assert result.schedule[5] == "255,255,255,255,0,255"
    assert result.errors == 0
    assert result.complete


async def test_split_replies_are_joined(harness: Harness) -> None:
    """A reply that arrives in two TCP segments is still one value."""
    await harness.stove().session(split=True)
    await asyncio.sleep(0.05)

    assert harness.results[0].values[4101] == 262
    assert harness.results[0].values[4105] == 7000


async def test_replies_in_the_real_stove_format(harness: Harness) -> None:
    """Bare replies as the real stove sends them; spaces and `;` around a value are padding."""
    await harness.stove(VERSION=b"LHBGR,UI,HW4.0.0,SW2.0.99", GETPARAM4100=b"  ;0", GETPARAM4105=b"7000").session()
    await asyncio.sleep(0.05)

    result = harness.results[0]
    assert result.version == "LHBGR,UI,HW4.0.0,SW2.0.99"
    assert result.values[4100] == 0
    assert result.values[4105] == 7000
    assert result.errors == 0


async def test_late_reply_does_not_shift_values(harness: Harness) -> None:
    """A reply that arrives after its timeout is dropped instead of landing on the next parameter."""
    await harness.stove(GETPARAM4100=b"17").session(slow={"GETPARAM4100": 0.4})
    await asyncio.sleep(0.05)

    result = harness.results[0]
    assert 4100 not in result.values
    assert result.values[4105] == 7000
    assert 17 not in result.values.values()
    assert result.errors == 1


async def test_missing_reply_is_skipped(harness: Harness) -> None:
    """A parameter the stove does not answer times out; the rest of the session goes on."""
    stove = harness.stove()
    del stove.replies["GETPARAM4100"]
    await stove.session()
    await asyncio.sleep(0.05)

    result = harness.results[0]
    assert 4100 not in result.values
    assert result.values[4105] == 7000
    assert result.errors == 1
    assert result.complete


async def test_silent_stove_ends_session(port: int, make_stove: Callable[..., Any]) -> None:
    """After three timeouts in a row the session ends instead of asking for every parameter."""
    harness = Harness(port, make_stove, params=[1, 2, 3, 4, 5, 6])
    await harness.server.async_start()
    try:
        stove = harness.stove()
        await stove.session()
        await asyncio.sleep(0.05)
    finally:
        await harness.server.async_stop()

    assert stove.received == ["VERSION", "GETPARAM1", "GETPARAM2", "GETPARAM3", "BYE"]
    assert harness.results[0].errors == 3
    assert not harness.results[0].complete


async def test_hang_up_keeps_partial_values(harness: Harness) -> None:
    """A stove that hangs up mid-session ends it at once, and the values read so far are kept."""
    await harness.stove().session(hang_up_after=3)
    await asyncio.sleep(0.05)

    (result,) = harness.results
    assert result.values == {4101: 262}
    assert not result.complete


async def test_queued_write_is_sent_and_cleared(harness: Harness) -> None:
    """A queued write goes out before the reads and leaves the queue once acknowledged."""
    harness.server.queue_write(4096, 1)
    stove = harness.stove(**{"SETPARAM4096=1": b"OK", "GETPARAM4096": b"1"})
    await stove.session()
    await asyncio.sleep(0.05)

    assert stove.received[1] == "SETPARAM4096=1"
    assert harness.results[0].written == {4096: 1}
    assert harness.results[0].values[4096] == 1
    assert harness.server.pending_writes == {}


def schedule_reads(stove: Any) -> list[str]:
    """
    Return the schedule commands a fake stove received.

    Returns:
        The `GETPARAM2,<slot>` commands in order.

    """
    return [command for command in stove.received if command.startswith("GETPARAM2,")]


async def test_schedule_is_read_less_often(harness: Harness) -> None:
    """The schedule is read in the first session, then not again until the schedule interval has passed."""
    first = harness.stove()
    await first.session()
    second = harness.stove()
    await second.session()
    await asyncio.sleep(0.05)

    assert len(schedule_reads(first)) == 6
    assert schedule_reads(second) == []
    assert "GETPARAM4101" in second.received
    assert harness.results[1].schedule == {}


async def test_schedule_is_read_again_after_the_interval(port: int, make_stove: Callable[..., Any]) -> None:
    """Once the interval has passed, the next session reads the schedule again."""
    harness = Harness(port, make_stove, schedule_interval=0)
    await harness.server.async_start()
    try:
        first, second = harness.stove(), harness.stove()
        await first.session()
        await second.session()
    finally:
        await harness.server.async_stop()

    assert len(schedule_reads(first)) == len(schedule_reads(second)) == 6


async def test_incomplete_schedule_is_retried(harness: Harness) -> None:
    """A slot without a reply makes the next session read the whole schedule again."""
    first = harness.stove()
    del first.replies["GETPARAM2,3"]
    await first.session()
    second = harness.stove()
    await second.session()
    await asyncio.sleep(0.05)

    assert 3 not in harness.results[0].schedule
    assert len(schedule_reads(second)) == 6
    assert harness.results[1].schedule[3] == "2,0,4,30,127,3"


async def test_untested_firmware_gets_no_writes(harness: Harness) -> None:
    """On firmware the protocol was not checked against, queued writes are dropped instead of sent."""
    harness.server.queue_write(4096, 1)
    stove = harness.stove(VERSION=b"LHBGR,UI,HW4.0.0,SW9.9.9")
    await stove.session()
    await asyncio.sleep(0.05)

    assert not [command for command in stove.received if command.startswith("SETPARAM")]
    assert harness.results[0].blocked_writes == {4096: 1}
    assert harness.server.pending_writes == {}
    assert harness.results[0].values[4105] == 7000


async def test_rejected_write_stays_queued(harness: Harness) -> None:
    """A write the stove rejects stays queued for the next session."""
    harness.server.queue_write(4096, 1)
    await harness.stove(**{"SETPARAM4096=1": b"ERR"}).session()
    await asyncio.sleep(0.05)

    assert harness.results[0].failed_writes == {4096: "ERR"}
    assert harness.server.pending_writes == {4096: 1}


@pytest.mark.parametrize(
    ("param", "value"),
    [
        pytest.param(52, 1, id="read-only-param"),
        pytest.param(51, 11, id="power-too-high"),
        pytest.param(4096, 7000, id="on-off-out-of-range"),
    ],
)
async def test_disallowed_write_is_never_sent(harness: Harness, param: int, value: int) -> None:
    """A write outside the allowlist is refused when queued, so no session ever sends it."""
    with pytest.raises(LohbergerStoveWriteNotAllowedError):
        harness.server.queue_write(param, value)
    stove = harness.stove()
    await stove.session()
    await asyncio.sleep(0.05)

    assert harness.server.pending_writes == {}
    assert not [command for command in stove.received if command.startswith("SETPARAM")]


async def test_schedule_write_is_sent_and_read_back(harness: Harness) -> None:
    """A queued schedule write goes out after VERSION and makes the same session read the schedule again."""
    first = harness.stove()
    await first.session()
    harness.server.queue_schedule_write(4, "6,0,8,0,31,3")
    second = harness.stove(**{"SETTIMES2,4,6,0,8,0,31,3": b"OK", "GETPARAM2,4": b"6,0,8,0,31,3"})
    await second.session()
    await asyncio.sleep(0.05)

    assert second.received[1] == "SETTIMES2,4,6,0,8,0,31,3"
    assert harness.results[1].written_schedule == {4: "6,0,8,0,31,3"}
    assert len(schedule_reads(second)) == 6
    assert harness.results[1].schedule[4] == "6,0,8,0,31,3"
    assert harness.server.pending_schedule == {}


async def test_rejected_schedule_write_stays_queued(harness: Harness) -> None:
    """A schedule write the stove does not acknowledge stays queued for the next session."""
    harness.server.queue_schedule_write(4, "6,0,8,0,31,3")
    await harness.stove(**{"SETTIMES2,4,6,0,8,0,31,3": b"ERR"}).session()
    await asyncio.sleep(0.05)

    assert harness.results[0].failed_schedule == {4: "ERR"}
    assert harness.server.pending_schedule == {4: "6,0,8,0,31,3"}


async def test_untested_firmware_gets_no_schedule_writes(harness: Harness) -> None:
    """On untested firmware queued schedule writes are dropped, like parameter writes."""
    harness.server.queue_schedule_write(4, "6,0,8,0,31,3")
    stove = harness.stove(VERSION=b"LHBGR,UI,HW4.0.0,SW9.9.9")
    await stove.session()
    await asyncio.sleep(0.05)

    assert not [command for command in stove.received if command.startswith("SETTIMES")]
    assert harness.results[0].blocked_schedule == {4: "6,0,8,0,31,3"}
    assert harness.server.pending_schedule == {}


async def test_disallowed_schedule_write_is_never_sent(harness: Harness) -> None:
    """A schedule write outside the allowed ranges is refused when queued."""
    with pytest.raises(LohbergerStoveWriteNotAllowedError):
        harness.server.queue_schedule_write(6, "6,0,8,0,31,3")
    with pytest.raises(LohbergerStoveWriteNotAllowedError):
        harness.server.queue_schedule_write(0, "25,0,8,0,31,3")

    assert harness.server.pending_schedule == {}


async def test_new_connection_replaces_stuck_session(harness: Harness) -> None:
    """A stove that reconnects while the old session hangs gets a fresh session."""
    reader, writer = await asyncio.open_connection(HOST, harness.port)
    await reader.read(256)  # VERSION, never answered: the session waits for the reply.

    await harness.stove().session()
    await asyncio.sleep(0.05)

    assert any(result.values.get(4101) == 262 for result in harness.results)
    writer.close()
    await writer.wait_closed()


async def test_stop_frees_the_port(harness: Harness) -> None:
    """After stopping, the port can be bound again right away."""
    await harness.server.async_stop()
    await harness.server.async_start()
