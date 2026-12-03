import time

import bluesky.plan_stubs as bps
from bluesky.utils import MsgGenerator
from dodal.common import inject
from dodal.devices.beamlines.i15_1.beam_health import BeamHealth
from dodal.log import LOGGER

beam_health = inject("beam_health")


def wait_for_beam(beam_health: BeamHealth = beam_health) -> MsgGenerator[None]:  #
    t_start = time.monotonic()
    alerted = False
    while True:
        healthy: bool = yield from bps.rd(beam_health)
        if healthy:
            if (
                time.monotonic() - t_start
            ) < 60:  # should this time be defined in config?
                break
            LOGGER.warning(
                "Beam restored. Beam was not healthy for "
                f"{time.monotonic() - t_start}s.",
                "Waiting 5 mins before continuing.",
            )
            time.sleep(
                300
            )  # 3. if wait > 60 seconds, wait for another 300 seconds before finishing
            alert_beamline_staff(
                "Beam is healthy. Queue will now continue"
            )  # 4. if wait >60 seconds. ping a message at end of plan
            break

        if (
            time.monotonic() - t_start
        ) >= 60:  # 2. if wait more than 60 seconds, send a notification
            if not alerted:
                alert_beamline_staff(
                    f"Beam has not been healthy for {time.monotonic() - t_start} seconds"
                )
                alerted = True  # stops multiple alerts being sent

        LOGGER.warning(
            f"Beam has not been healthy for {time.monotonic() - t_start} seconds"
        )

        yield from bps.sleep(10)


def alert_beamline_staff(message: str):
    pass
