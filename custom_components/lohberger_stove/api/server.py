"""
TCP server the stove connects to.

Each connection is one session:

1. `VERSION` — the reply is the stove's firmware string.
2. Queued writes — `SETPARAM<param>=<value>` and `SETTIMES2,<slot>,...` each, one acknowledgement each; dropped
   unless the firmware is tested.
3. `GETPARAM<param>` once for every distinct parameter that is configured, then — at most every `schedule_interval`
   seconds, and always after a schedule write — `GETPARAM2,<slot>` for each slot of the heating schedule.
4. `BYE`, then the connection closes.

A session never hangs: every read has a timeout, the whole session has a hard limit, a new
connection replaces a stale one, and a stove that hangs up ends the session at once instead of producing a stream of
errors.
"""

import asyncio
from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass, field
import re
from typing import TYPE_CHECKING

from custom_components.lohberger_stove.const import LOGGER
from custom_components.lohberger_stove.utils.datapoints import RawValue, is_write_allowed, parse_raw_value
from custom_components.lohberger_stove.utils.firmware import parse_firmware
from custom_components.lohberger_stove.utils.schedule import (
    SCHEDULE_SLOTS,
    is_schedule_write_allowed,
    schedule_command,
    schedule_write_command,
)

from .connection import LohbergerStoveConnection
from .exceptions import (
    LohbergerStoveApiClientCommunicationError,
    LohbergerStoveConnectionClosedError,
    LohbergerStoveWriteNotAllowedError,
)

if TYPE_CHECKING:
    from asyncio import StreamReader, StreamWriter

# After this many timeouts in a row the stove is considered gone and the session ends.
MAX_CONSECUTIVE_TIMEOUTS = 3
BYE_TIMEOUT = 1.0
NAK_PATTERN = re.compile(r"(ERR|FAIL|NAK|NOK)", re.IGNORECASE)


@dataclass(slots=True)
class LohbergerStoveSessionResult:
    """What one stove session produced."""

    peer: str
    version: str | None = None
    values: dict[int, RawValue] = field(default_factory=dict)
    schedule: dict[int, str] = field(default_factory=dict)
    written: dict[int, int] = field(default_factory=dict)
    failed_writes: dict[int, str] = field(default_factory=dict)
    blocked_writes: dict[int, int] = field(default_factory=dict)
    written_schedule: dict[int, str] = field(default_factory=dict)
    failed_schedule: dict[int, str] = field(default_factory=dict)
    blocked_schedule: dict[int, str] = field(default_factory=dict)
    errors: int = 0
    complete: bool = False


class LohbergerStoveServer:
    """Listen for the stove and run one session per connection."""

    def __init__(
        self,
        host: str,
        port: int,
        *,
        params: Callable[[], Iterable[int]],
        on_session: Callable[[LohbergerStoveSessionResult], None],
        read_timeout: float,
        command_delay: float,
        session_timeout: float,
        schedule_interval: float,
    ) -> None:
        """
        Set up the server; nothing listens until `async_start`.

        Args:
            host: Address to listen on.
            port: TCP port to listen on.
            params: Returns the parameters to read in a session.
            on_session: Called in the event loop with the result of every session.
            read_timeout: Seconds to wait for one reply.
            command_delay: Seconds to pause between two commands.
            session_timeout: Hard limit for one whole session, in seconds.
            schedule_interval: Read the heating schedule at most this often, in seconds.

        """
        self._host = host
        self._port = port
        self._params = params
        self._on_session = on_session
        self._read_timeout = read_timeout
        self._command_delay = command_delay
        self._session_timeout = session_timeout
        self._server: asyncio.Server | None = None
        self._session_task: asyncio.Task[None] | None = None
        self._pending: dict[int, int] = {}
        self._pending_schedule: dict[int, str] = {}
        self._schedule_interval = schedule_interval
        self._schedule_read_at: float | None = None

    @property
    def pending_writes(self) -> dict[int, int]:
        """Writes waiting for the next session, by parameter."""
        return dict(self._pending)

    def queue_write(self, param: int, value: int) -> None:
        """
        Queue `SETPARAM<param>=<value>` for the next session; a newer write to the same parameter replaces it.

        Raises:
            LohbergerStoveWriteNotAllowedError: If the parameter is read-only or the value is outside its range.

        """
        if not is_write_allowed(param, value):
            raise LohbergerStoveWriteNotAllowedError(f"SETPARAM{param}={value} is not allowed")
        self._pending[param] = value

    @property
    def pending_schedule(self) -> dict[int, str]:
        """Schedule writes waiting for the next session: the six fields by slot."""
        return dict(self._pending_schedule)

    def queue_schedule_write(self, slot: int, fields: str) -> None:
        """
        Queue `SETTIMES2,<slot>,<fields>` for the next session; a newer write to the same slot replaces it.

        Raises:
            LohbergerStoveWriteNotAllowedError: If the slot does not exist or a field is out of range.

        """
        if not is_schedule_write_allowed(slot, fields):
            raise LohbergerStoveWriteNotAllowedError(f"{schedule_write_command(slot, fields)} is not allowed")
        self._pending_schedule[slot] = fields

    async def async_start(self) -> None:
        """
        Start listening.

        Raises:
            LohbergerStoveApiClientCommunicationError: If the address cannot be bound.

        """
        try:
            self._server = await asyncio.start_server(
                self._handle_client,
                self._host,
                self._port,
                reuse_address=True,
            )
        except OSError as err:
            msg = f"Cannot listen on {self._host}:{self._port}: {err}"
            raise LohbergerStoveApiClientCommunicationError(msg) from err
        LOGGER.debug("Listening for the stove on %s:%s", self._host, self._port)

    async def async_stop(self) -> None:
        """Stop listening and end a running session."""
        if self._server is not None:
            self._server.close()
        await self._cancel_session()
        if self._server is not None:
            with suppress(TimeoutError):
                await asyncio.wait_for(self._server.wait_closed(), timeout=5)
            self._server = None

    async def _cancel_session(self) -> None:
        task = self._session_task
        if task is None or task.done() or task is asyncio.current_task():
            return
        task.cancel()
        await asyncio.wait([task], timeout=5)

    async def _handle_client(self, reader: StreamReader, writer: StreamWriter) -> None:
        """Run one session; called by asyncio for every accepted connection."""
        if self._session_task is not None and not self._session_task.done():
            LOGGER.debug("New stove connection while a session is still running; ending the old one")
            await self._cancel_session()
        self._session_task = asyncio.current_task()

        connection = LohbergerStoveConnection(reader, writer, read_timeout=self._read_timeout)
        result = LohbergerStoveSessionResult(peer=connection.peer)
        LOGGER.debug("Stove connected from %s", connection.peer)
        try:
            async with asyncio.timeout(self._session_timeout):
                await self._run_session(connection, result)
        except TimeoutError:
            LOGGER.warning("Stove session from %s exceeded %ss and was ended", connection.peer, self._session_timeout)
        except LohbergerStoveConnectionClosedError:
            LOGGER.debug("Stove closed the connection mid-session")
        except OSError as err:
            LOGGER.debug("Stove session from %s failed: %s", connection.peer, err)
        finally:
            await connection.close()
            if self._session_task is asyncio.current_task():
                self._session_task = None

        if result.errors:
            LOGGER.debug("Stove session finished with %d errors", result.errors)
        if result.version is not None or result.values or result.schedule or result.written or result.written_schedule:
            self._on_session(result)

    async def _run_session(self, connection: LohbergerStoveConnection, result: LohbergerStoveSessionResult) -> None:
        result.version = await connection.command("VERSION")
        if parse_firmware(result.version).tested:
            await self._send_writes(connection, result)
            await self._send_schedule_writes(connection, result)
        elif self._pending or self._pending_schedule:
            result.blocked_writes = dict(self._pending)
            result.blocked_schedule = dict(self._pending_schedule)
            self._pending.clear()
            self._pending_schedule.clear()
            LOGGER.warning(
                "Not sending %d writes: stove firmware %r is untested",
                len(result.blocked_writes) + len(result.blocked_schedule),
                result.version,
            )
        if result.written_schedule:
            self._schedule_read_at = None
        all_read = await self._read_params(connection, result)
        with suppress(TimeoutError, LohbergerStoveConnectionClosedError, OSError):
            await connection.command("BYE", timeout=BYE_TIMEOUT)
        result.complete = all_read

    async def _send_writes(self, connection: LohbergerStoveConnection, result: LohbergerStoveSessionResult) -> None:
        for param, value in list(self._pending.items()):
            await asyncio.sleep(self._command_delay)
            try:
                ack = await connection.command(f"SETPARAM{param}={value}")
            except TimeoutError:
                result.errors += 1
                result.failed_writes[param] = "timeout"
                LOGGER.warning("Stove did not acknowledge SETPARAM%s=%s; it stays queued", param, value)
                continue
            if NAK_PATTERN.search(ack):
                result.errors += 1
                result.failed_writes[param] = ack
                LOGGER.warning("Stove rejected SETPARAM%s=%s with %r; it stays queued", param, value, ack)
                continue
            result.written[param] = value
            if self._pending.get(param) == value:
                del self._pending[param]

    async def _send_schedule_writes(
        self, connection: LohbergerStoveConnection, result: LohbergerStoveSessionResult
    ) -> None:
        for slot, fields in list(self._pending_schedule.items()):
            await asyncio.sleep(self._command_delay)
            command = schedule_write_command(slot, fields)
            try:
                ack = await connection.command(command)
            except TimeoutError:
                result.errors += 1
                result.failed_schedule[slot] = "timeout"
                LOGGER.warning("Stove did not acknowledge %s; it stays queued", command)
                continue
            if NAK_PATTERN.search(ack):
                result.errors += 1
                result.failed_schedule[slot] = ack
                LOGGER.warning("Stove rejected %s with %r; it stays queued", command, ack)
                continue
            result.written_schedule[slot] = fields
            if self._pending_schedule.get(slot) == fields:
                del self._pending_schedule[slot]

    async def _read_params(self, connection: LohbergerStoveConnection, result: LohbergerStoveSessionResult) -> bool:
        """
        Read every configured parameter once, then every slot of the heating schedule.

        Returns:
            False when the session was given up because the stove stopped answering.

        """
        reads: list[tuple[str, int, bool]] = [
            (f"GETPARAM{param}", param, False) for param in dict.fromkeys(self._params())
        ]
        schedule_due = self._schedule_due()
        if schedule_due:
            reads += [(schedule_command(slot), slot, True) for slot in range(SCHEDULE_SLOTS)]
        consecutive_timeouts = 0
        for command, key, is_schedule in reads:
            await asyncio.sleep(self._command_delay)
            try:
                reply = await connection.command(command)
            except TimeoutError:
                result.errors += 1
                consecutive_timeouts += 1
                if consecutive_timeouts >= MAX_CONSECUTIVE_TIMEOUTS:
                    LOGGER.warning("Stove stopped answering after %d values; ending the session", len(result.values))
                    return False
                continue
            consecutive_timeouts = 0
            if not reply:
                result.errors += 1
                continue
            if is_schedule:
                result.schedule[key] = reply
            else:
                result.values[key] = parse_raw_value(reply)
        if schedule_due and len(result.schedule) == SCHEDULE_SLOTS:
            self._schedule_read_at = asyncio.get_running_loop().time()
        return True

    def _schedule_due(self) -> bool:
        """Whether the heating schedule was never read completely, or longer ago than the schedule interval."""
        if self._schedule_read_at is None:
            return True
        return asyncio.get_running_loop().time() - self._schedule_read_at >= self._schedule_interval
