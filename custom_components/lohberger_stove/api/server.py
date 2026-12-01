"""
TCP server the stove connects to.

Each connection is one session:

1. `VERSION` — the reply is the stove's firmware string.
2. Queued writes — `SETPARAM<param>=<value>` each, one acknowledgement each; dropped unless the firmware is tested.
3. `GETPARAM<param>` once for every distinct parameter that is configured.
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
    written: dict[int, int] = field(default_factory=dict)
    failed_writes: dict[int, str] = field(default_factory=dict)
    blocked_writes: dict[int, int] = field(default_factory=dict)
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
        if result.version is not None or result.values or result.written:
            self._on_session(result)

    async def _run_session(self, connection: LohbergerStoveConnection, result: LohbergerStoveSessionResult) -> None:
        result.version = await connection.command("VERSION")
        if parse_firmware(result.version).tested:
            await self._send_writes(connection, result)
        elif self._pending:
            result.blocked_writes = dict(self._pending)
            self._pending.clear()
            LOGGER.warning(
                "Not sending %d writes: stove firmware %r is untested", len(result.blocked_writes), result.version
            )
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

    async def _read_params(self, connection: LohbergerStoveConnection, result: LohbergerStoveSessionResult) -> bool:
        """
        Read every configured parameter once.

        Returns:
            False when the session was given up because the stove stopped answering.

        """
        consecutive_timeouts = 0
        for param in dict.fromkeys(self._params()):
            await asyncio.sleep(self._command_delay)
            try:
                reply = await connection.command(f"GETPARAM{param}")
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
            result.values[param] = parse_raw_value(reply)
        return True
