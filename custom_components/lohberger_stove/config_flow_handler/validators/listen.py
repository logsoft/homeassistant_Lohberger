"""Check that Home Assistant can listen on the address the stove should connect to."""

import asyncio
import socket


async def validate_listen_address(host: str, port: int) -> None:
    """
    Bind the address briefly and release it again.

    Raises:
        OSError: If the address is invalid or the port is already in use.

    """
    server = await asyncio.start_server(_reject, host, port, reuse_address=True, family=socket.AF_UNSPEC)
    server.close()
    await server.wait_closed()


async def _reject(_reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    writer.close()
