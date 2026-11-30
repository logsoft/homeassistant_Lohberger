"""Exceptions raised by the stove server."""


class LohbergerStoveApiClientError(Exception):
    """Base error of the stove server."""


class LohbergerStoveApiClientCommunicationError(LohbergerStoveApiClientError):
    """The server cannot listen, or a stove session failed."""


class LohbergerStoveWriteNotAllowedError(LohbergerStoveApiClientError):
    """A write to a read-only parameter, or with a value outside the allowed range, was refused."""


class LohbergerStoveConnectionClosedError(LohbergerStoveApiClientCommunicationError):
    """The stove closed the connection in the middle of a session."""
