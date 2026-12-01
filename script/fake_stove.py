#!/usr/bin/env python3
"""
Pretend to be the stove: connect to the integration, answer its commands, print what it sends.

Usage:
    script/fake_stove.py [--host 127.0.0.1] [--port 50505] [--every 0]

With --every N it reconnects every N seconds, the way the real stove does. Every GETPARAM gets a plausible value;
SETPARAM and SETTIMES2 are acknowledged with OK and remembered, so the next read returns the written value.
"""

import argparse
import asyncio
import random

VALUES: dict[int, int] = {
    51: 5,  # Power setting, 5-10
    4096: 1,  # On/off
    4101: 262,  # Boiler temperature, quarter degrees (65.5 °C)
    4102: 1800,  # Flame temperature
    4103: 560,  # Flue gas temperature
    4105: 7000,  # Door closed
    4112: 45,  # Fan percent
}


# The heating schedule as recorded from a real stove.
SCHEDULE = {
    "0": b"7,23,9,30,123,3",
    "1": b"13,0,16,30,127,3",
    "2": b"19,0,21,30,127,3",
    "3": b"2,0,4,30,127,3",
}


def reply_for(command: str) -> bytes:
    """
    Answer one command.

    Returns:
        The reply bytes; like the real stove, without a terminator.

    """
    if command == "VERSION":
        return b"LHBGR,UI,HW4.0.0,SW2.0.99"
    if command == "BYE":
        return b"BYE"
    if command.startswith("SETPARAM"):
        param, _, value = command.removeprefix("SETPARAM").partition("=")
        VALUES[int(param)] = int(value)
        return b"OK"
    if command.startswith("SETTIMES2,"):
        slot, _, fields = command.removeprefix("SETTIMES2,").partition(",")
        *_, days, mode = fields.split(",")
        SCHEDULE[slot] = fields.encode() if days != "0" else f"255,255,255,255,0,{mode}".encode()
        return b"OK"
    if command.startswith("GETPARAM2,"):
        return SCHEDULE.get(command.removeprefix("GETPARAM2,"), b"255,255,255,255,0,255")
    if command.startswith("GETPARAM"):
        param = int(command.removeprefix("GETPARAM"))
        value = VALUES.get(param, random.randint(0, 100))
        return str(value).encode()
    return b"ERR"


async def session(host: str, port: int) -> None:
    """Run one session until the integration says BYE."""
    reader, writer = await asyncio.open_connection(host, port)
    try:
        while data := await asyncio.wait_for(reader.read(256), timeout=30):
            command = data.decode()
            reply = reply_for(command)
            print(f"{command:<20} -> {reply.decode()}")
            writer.write(reply)
            await writer.drain()
            if command == "BYE":
                break
    finally:
        writer.close()
        await writer.wait_closed()


async def main() -> None:
    """Parse arguments and run one session or a loop of them."""
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=50505)
    parser.add_argument("--every", type=float, default=0, help="reconnect every N seconds (0 = run once)")
    args = parser.parse_args()
    while True:
        await session(args.host, args.port)
        if not args.every:
            return
        await asyncio.sleep(args.every)


if __name__ == "__main__":
    asyncio.run(main())
