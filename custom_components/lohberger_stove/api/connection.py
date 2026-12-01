"""
One TCP connection from the stove.

The stove answers each command with one bare reply and no terminator: `243`, `OK`, `LHBGR,UI,HW4.0.0,SW2.0.96`, and
once `  ;0`. It only sends after a command, so a reply is everything that arrives until the line goes quiet for a
moment; a reply TCP happens to split into two segments is joined that way. Spaces and `;` around the reply are padding
and are stripped.
"""

import asyncio
from contextlib import suppress
from typing import TYPE_CHECKING

from custom_components.lohberger_stove.const import LOGGER

from .exceptions import LohbergerStoveConnectionClosedError

if TYPE_CHECKING:
    from asyncio import StreamReader, StreamWriter

CHUNK_SIZE = 256
MAX_REPLY = 4096
# How long the line must stay quiet before a reply counts as complete. The stove answers within a few milliseconds.
REPLY_QUIET_TIME = 0.05
# After a timeout, how long to wait for a late reply to the timed-out command before sending the next one.
RESYNC_QUIET_TIME = 0.3
REPLY_PADDING = " ;\r\n\t\x00"


class LohbergerStoveConnection:
    """Send commands to the stove and read their replies."""

    def __init__(
        self,
        reader: StreamReader,
        writer: StreamWriter,
        *,
        read_timeout: float,
        quiet_time: float = REPLY_QUIET_TIME,
    ) -> None:
        """Wrap an accepted stream."""
        self._reader = reader
        self._writer = writer
        self._read_timeout = read_timeout
        self._quiet_time = quiet_time
        self._out_of_sync = False
        self.peer: str = str(writer.get_extra_info("peername"))

    async def command(self, command: str, *, timeout: float | None = None) -> str:
        """
        Send one command and return its reply.

        Args:
            command: The command text, e.g. `GETPARAM4101`.
            timeout: Overrides the read timeout for this command.

        Returns:
            The reply text without surrounding spaces and `;`.

        Raises:
            TimeoutError: If no reply arrived in time; a late reply is dropped before the next command.
            LohbergerStoveConnectionClosedError: If the stove closed the connection.

        """
        await self._resync()
        self._writer.write(command.encode())
        await self._writer.drain()
        try:
            raw = await self._read_reply(timeout or self._read_timeout)
        except TimeoutError:
            self._out_of_sync = True
            raise
        reply = raw.decode(errors="replace").strip(REPLY_PADDING)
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
        """After a timeout, drop a late reply so it cannot be taken for the answer to the next command."""
        if not self._out_of_sync:
            return
        self._out_of_sync = False
        while True:
            try:
                chunk = await asyncio.wait_for(self._reader.read(CHUNK_SIZE), RESYNC_QUIET_TIME)
            except TimeoutError:
                return
            if not chunk:
                raise LohbergerStoveConnectionClosedError
            LOGGER.debug("Discarding late reply bytes: %r", chunk)

    async def _read_reply(self, timeout: float) -> bytes:
        """
        Wait for the first bytes of the reply, then collect more until the line goes quiet.

        Returns:
            All bytes of the reply.

        Raises:
            TimeoutError: If nothing arrived within the timeout.
            LohbergerStoveConnectionClosedError: If the stove closed the connection before replying.

        """
        first = await asyncio.wait_for(self._reader.read(CHUNK_SIZE), timeout)
        if not first:
            raise LohbergerStoveConnectionClosedError
        reply = bytearray(first)
        while len(reply) <= MAX_REPLY:
            try:
                chunk = await asyncio.wait_for(self._reader.read(CHUNK_SIZE), self._quiet_time)
            except TimeoutError:
                break
            if not chunk:
                break
            reply.extend(chunk)
        return bytes(reply)
