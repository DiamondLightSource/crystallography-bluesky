import time
from logging import Logger
from typing import Any, Literal

import bluesky.plan_stubs as bps
from bluesky.utils import MsgGenerator
from dodal.common import inject
from dodal.devices.beamlines.i15_1.beam_health import BeamHealth
from dodal.log import LOGGER

beam_health = inject("beam_health")

LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]


def notify(  # once DII toolbox exists, this should be replaced by the toolbox function
    message: str,
    level: LogLevel = "INFO",
    logger: Logger = LOGGER,
    **kwargs: Any,
):
    """Format a log message such that it gets picked up by graylog notifications and
    sent to slack. For example, when the instrument is set to "i15-1",
    logs from this function will be picked up by this
    event definition: https://graylog.diamond.ac.uk/alerts/definitions/6adb2e7cc6cc415af7f2c9fb
    and sent to slack by this notification:
    https://graylog.diamond.ac.uk/alerts/notifications/6abbfaefc6cc415af78f167a

    Args:
        message (str): The message to be logged
        level (LogLevel, optional): The severity level of the log. Defaults to "INFO".
        logger (Logger, optional): The logger to make the log.
    """
    kwargs["extra"] = {
        **kwargs.get("extra", {}),
        "event_type": "notification",
    }

    getattr(logger, level.lower())(message, **kwargs)


def wait_for_beam(beam_health: BeamHealth = beam_health) -> MsgGenerator[None]:
    t_start = time.monotonic()
    alerted = False
    while True:
        healthy: bool = yield from bps.rd(beam_health)
        if healthy:
            if not alerted:
                break
            LOGGER.warning(
                "Beam restored. Beam was not healthy for "
                f"{time.monotonic() - t_start}s.",
                "Waiting 5 mins before continuing.",
            )
            yield from bps.sleep(300)  # issue 235  - remove hard coded times
            still_healthy: bool = yield from bps.rd(beam_health)
            if still_healthy:
                notify("Beam is healthy. Queue will now continue.", "INFO")
                break

        if (time.monotonic() - t_start) >= 60 and not alerted:  # issue 235
            notify(
                f"Beam has not been healthy for {time.monotonic() - t_start}s",
                "WARNING",
            )
            alerted = True  # stop multiple alerts being sent

        LOGGER.warning(
            f"Beam has not been healthy for {time.monotonic() - t_start} seconds"
        )

        yield from bps.sleep(10)
