"""
API package for lohberger_stove.

The stove is the client here: it dials in to a TCP server on its own schedule, and during each connection
("session") the server asks for every configured parameter and sends queued writes. This package holds that server.

Exception hierarchy:
    LohbergerStoveApiClientError (base)
    └── LohbergerStoveApiClientCommunicationError (cannot listen, session failure)
        └── LohbergerStoveConnectionClosedError (stove hung up mid-session)
    └── LohbergerStoveWriteNotAllowedError (write outside the fixed allowlist)

Only the coordinator imports this package.
"""

from .exceptions import (
    LohbergerStoveApiClientCommunicationError,
    LohbergerStoveApiClientError,
    LohbergerStoveConnectionClosedError,
    LohbergerStoveWriteNotAllowedError,
)
from .server import LohbergerStoveServer, LohbergerStoveSessionResult

__all__ = [
    "LohbergerStoveApiClientCommunicationError",
    "LohbergerStoveApiClientError",
    "LohbergerStoveConnectionClosedError",
    "LohbergerStoveServer",
    "LohbergerStoveSessionResult",
    "LohbergerStoveWriteNotAllowedError",
]
