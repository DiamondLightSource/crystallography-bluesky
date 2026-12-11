import time

import bluesky.plan_stubs as bps
from bluesky.utils import MsgGenerator
from daq_config_server.models.i15_1.beamline_parameters import (
    BeamlineParameters as I151BeamlineParameters,
)
from dodal.common import inject
from dodal.common.beamlines.beamline_utils import get_config_client
from dodal.devices.beamlines.i15_1.beam_health import BeamHealth
from dodal.log import LOGGER

from crystallography_bluesky.log_utils import notify

beam_health = inject("beam_health")
BEAMLINE_PARAMETERS_CONFIG_PATH = (
    "/dls_sw/i15-1/software/daq_configuration/beamline_parameters.toml"
)


def wait_for_beam(beam_health: BeamHealth = beam_health) -> MsgGenerator[None]:
    t_start = time.monotonic()
    alerted = False

    config_client = get_config_client()
    beamline_params: I151BeamlineParameters = config_client.get_file_contents(
        BEAMLINE_PARAMETERS_CONFIG_PATH,
        desired_return_type=I151BeamlineParameters,
    )
    time_before_alert: int = beamline_params.wait_for_beam_params.time_before_alert_s
    wait_after_returning: int = (
        beamline_params.wait_for_beam_params.wait_after_beam_return_s
    )

    while True:
        healthy: bool = yield from bps.rd(beam_health)
        current_time = time.monotonic()
        time_diff = current_time - t_start
        if healthy:
            if not alerted:
                break
            LOGGER.warning(
                f"Beam restored. Beam was not healthy for {time_diff}s."
                + f"Waiting {wait_after_returning / 60}mins before continuing.",
            )
            yield from bps.sleep(
                wait_after_returning
            )  # https://github.com/DiamondLightSource/crystallography-bluesky/issues/235
            still_healthy: bool = yield from bps.rd(beam_health)
            if still_healthy:
                notify(
                    f"Beam is now healthy after {time_diff}s "
                    + f"and a {wait_after_returning}s sleep. Queue will now continue.",
                    LOGGER,
                    "INFO",
                )
                break
            else:
                LOGGER.warning(
                    f"Waited {wait_after_returning}s, beam is no longer healthy. "
                    + "Waiting again."
                )

        if (
            time_diff >= time_before_alert and not alerted
        ):  # https://github.com/DiamondLightSource/crystallography-bluesky/issues/235
            notify(
                f"Beam has not been healthy for {time_diff} seconds",
                LOGGER,
                "WARNING",
            )
            alerted = True
        else:
            LOGGER.warning(f"Beam has not been healthy for {time_diff} seconds")

        yield from bps.sleep(10)
