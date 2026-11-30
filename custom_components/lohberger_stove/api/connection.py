"""
One TCP connection from the stove, with reply framing.

TCP has no message boundaries, so a single `read()` can return half a reply or two replies at once, which would shift
values onto the wrong parameters. A reply therefore ends at the `;` terminator. A reply that never sends one counts as complete once the line goes quiet.
"""

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING

from custom_components.lohberger_stove.const import LOGGER

from .exceptions import LohbergerStoveConnectionClosedError

if TYPE_CHECKING:
    from asyncio import StreamReader, StreamWriter

TERMINATOR = b";"
CHUNK_SIZE = 256
MAX_REPLY = 4096


class LohbergerStoveConnection:
    """Send commands to the stove and read framed replies."""

    def __init__(
        self,
        reader: StreamReader,
        writer: StreamWriter,
        *,
        read_timeout: float,
        idle_timeout: float = 0.3,
    ) -> None:
        """Wrap an accepted stream."""
        self._reader = reader
        self._writer = writer
        self._read_timeout = read_timeout
        self._idle_timeout = idle_timeout
        self._buffer = bytearray()
        self._out_of_sync = False
        self.peer: str = str(writer.get_extra_info("peername"))

    async def command(self, command: str, *, until_quiet: bool = False, timeout: float | None = None) -> str:
        """
        Send one command and return its reply without the terminator.

        Args:
            command: The command text, e.g. `GETPARAM4101`.
            until_quiet: Read until the line goes quiet instead of stopping at `;`. Use it for replies that may
                contain `;` themselves, such as VERSION.
            timeout: Overrides the read timeout for this command.

        Returns:
            The reply text, stripped of whitespace and `;`.

        Raises:
            TimeoutError: If no reply arrived in time; the connection is then flagged out of sync.
            LohbergerStoveConnectionClosedError: If the stove closed the connection.

        """
        await self._resync()
        self._writer.write(command.encode())
        await self._writer.drain()
        try:
            if until_quiet:
                raw = await self._read_until_quiet(timeout or self._read_timeout)
            else:
                raw = await self._read_reply(timeout or self._read_timeout)
        except TimeoutError:
            self._out_of_sync = True
            raise
        reply = raw.decode(errors="replace").strip(" ;\r\n\t\x00")
        if LOGGER.isEnabledFor(10):
            LOGGER.debug("%s -> %r", command, reply)
        return reply

    async def close(self) -> None:
        """Close the connection and wait until the socket is gone."""
        if self._writer.is_closing():
            return
        self._writer.close()
        with suppress(TimeoutError, OSError):
            await asyncio.wait_for(self._writer.wait_closed(), timeout=2)

    async def _resync(self) -> None:
        """
        Drop bytes that belong to an earlier command before sending the next one.

        Leftovers in the buffer are always stale. After a timeout, a late reply may still be on its way, so wait for
        the line to go quiet and drop that too.
        """
        if self._buffer:
            LOGGER.debug("Discarding %d stale bytes: %r", len(self._buffer), bytes(self._buffer))
            self._buffer.clear()
        if not self._out_of_sync:
            return
        self._out_of_sync = False
        while True:
            try:
                chunk = await asyncio.wait_for(self._reader.read(CHUNK_SIZE), self._idle_timeout)
            except TimeoutError:
                return
            if not chunk:
                raise LohbergerStoveConnectionClosedError
            LOGGER.debug("Discarding late reply bytes: %r", chunk)

    async def _read_reply(self, timeout: float) -> bytes:
        """
        Read until the terminator. Without one, accept what arrived once the line goes quiet.

        Returns:
            The reply bytes before the terminator.

        Raises:
            TimeoutError: If nothing arrived within the timeout.
            LohbergerStoveConnectionClosedError: If the stove closed the connection before replying.

        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            index = self._buffer.find(TERMINATOR)
            if index >= 0:
                reply = bytes(self._buffer[:index])
                del self._buffer[: index + 1]
                return reply
            if len(self._buffer) > MAX_REPLY:
                return self._take_buffer()
            remaining = deadline - loop.time()
            if remaining <= 0:
                if self._buffer:
                    return self._take_buffer()
                raise TimeoutError
            wait = min(remaining, self._idle_timeout) if self._buffer else remaining
            try:
                chunk = await asyncio.wait_for(self._reader.read(CHUNK_SIZE), wait)
            except TimeoutError:
                if self._buffer:
                    return self._take_buffer()
                raise
            if not chunk:
                if self._buffer:
                    return self._take_buffer()
                raise LohbergerStoveConnectionClosedError
            self._buffer.extend(chunk)

    async def _read_until_quiet(self, timeout: float) -> bytes:
        """
        Read everything that arrives until the line goes quiet.

        Returns:
            All bytes received.

        Raises:
            TimeoutError: If nothing arrived within the timeout.
            LohbergerStoveConnectionClosedError: If the stove closed the connection before replying.

        """
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while True:
            remaining = deadline - loop.time()
            if remaining <= 0 and not self._buffer:
                raise TimeoutError
            wait = min(max(remaining, 0.01), self._idle_timeout) if self._buffer else remaining
            try:
                chunk = await asyncio.wait_for(self._reader.read(CHUNK_SIZE), wait)
            except TimeoutError:
                if self._buffer:
                    return self._take_buffer()
                raise
            if not chunk:
                if self._buffer:
                    return self._take_buffer()
                raise LohbergerStoveConnectionClosedError
            self._buffer.extend(chunk)
            if len(self._buffer) > MAX_REPLY:
                return self._take_buffer()

    def _take_buffer(self) -> bytes:
        data = bytes(self._buffer)
        self._buffer.clear()
        return data
