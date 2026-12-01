"""Constants for lohberger_stove."""

from logging import Logger, getLogger

LOGGER: Logger = getLogger(__package__)

DOMAIN = "lohberger_stove"
MANUFACTURER = "Lohberger"
MODEL = "Pellet stove"

# Where the stove connects to. The stove dials in on its own schedule; HA only listens.
DEFAULT_HOST = "0.0.0.0"
DEFAULT_PORT = 50505

# Options
CONF_DATAPOINTS = "datapoints"
CONF_AVAILABILITY_TIMEOUT = "availability_timeout"
CONF_READ_TIMEOUT = "read_timeout"
CONF_COMMAND_DELAY = "command_delay"

DEFAULT_AVAILABILITY_TIMEOUT = 10  # minutes without a stove session before entities go unavailable
DEFAULT_READ_TIMEOUT = 5.0  # seconds to wait for one reply
DEFAULT_COMMAND_DELAY = 10  # milliseconds between two commands

# The only parameters ever written to the stove, with the raw values allowed (inclusive): power on/off and power
# setting. A safety limit, deliberately not configurable, so no option can change the stove's setup parameters.
WRITABLE_PARAMS: dict[int, tuple[int, int]] = {
    51: (1, 10),
    4096: (0, 1),
}

# Software versions from the stove's VERSION reply that the protocol was checked against. Any other firmware gets a
# repair warning, and no write is sent to it.
TESTED_FIRMWARE: frozenset[str] = frozenset({"2.0.99"})

# The heating schedule changes only through the stove's panel or app, so it is read at most this often (seconds).
SCHEDULE_INTERVAL = 60.0

# Hard limit for one whole session, so a stuck connection can never block the next one.
SESSION_TIMEOUT = 120.0
