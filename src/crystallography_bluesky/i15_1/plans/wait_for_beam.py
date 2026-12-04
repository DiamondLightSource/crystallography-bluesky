import time

import bluesky.plan_stubs as bps
from bluesky.utils import MsgGenerator
from dodal.common import inject
from dodal.devices.beamlines.i15_1.beam_health import BeamHealth
from dodal.log import LOGGER

from crystallography_bluesky.log_utils import notify

beam_health = inject("beam_health")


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
            yield from bps.sleep(
                300
            )  # https://github.com/DiamondLightSource/crystallography-bluesky/issues/235
            still_healthy: bool = yield from bps.rd(beam_health)
            if still_healthy:
                notify("Beam is healthy. Queue will now continue.", LOGGER, "INFO")
                break

        if (
            (time.monotonic() - t_start) >= 60 and not alerted
        ):  # https://github.com/DiamondLightSource/crystallography-bluesky/issues/235
            notify(
                f"Beam has not been healthy for {time.monotonic() - t_start} seconds",
                LOGGER,
                "WARNING",
            )
            alerted = True
        else:
            LOGGER.warning(
                f"Beam has not been healthy for {time.monotonic() - t_start} seconds"
            )

        yield from bps.sleep(10)
