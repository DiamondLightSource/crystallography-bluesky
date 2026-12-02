import math
import os
from typing import Any

import bluesky.plan_stubs as bps
import bluesky.preprocessors as bpp
from bluesky.utils import MsgGenerator
from dodal.common import inject
from dodal.devices.motors import XYZStage
from dodal.log import LOGGER
from heliotrapi.models import AnalysisResult
from ophyd_async.core import StandardReadable
from pydantic import BaseModel

from crystallography_bluesky.i15_1.callbacks.analysis_callback import (
    I15_1_ANALYSIS_URL,
    TriggerAnalysisCallback,
)
from crystallography_bluesky.i15_1.plans.generic_collection import (
    CentringScanType,
    GenericCollectionDevices,
    generic_per_step_collection,
)

# Should get this from a config file https://github.com/DiamondLightSource/crystallography-bluesky/issues/134
DEFAULT_CENTRING_TTH_ANGLE = 10.0

# Allowance for floating point error when checking whole steps fit in the scan range
STEP_TOLERANCE = 1e-9

devices = inject("")
hexapod = inject("hexapod")
tth = inject("tth")


class CentreResult(BaseModel):
    analysis_result: AnalysisResult | None
    actual_move: float


def centre_sample(
    start_z: float,
    end_z: float,
    step_size: float,
    exposure_time: float,
    generic_collection_devices: GenericCollectionDevices = devices,
    hexapod: XYZStage = hexapod,
    baseline_devices: list[StandardReadable] | None = None,
    tth_angle: float = DEFAULT_CENTRING_TTH_ANGLE,
    metadata: dict[str, Any] | None = None,
) -> MsgGenerator[CentreResult]:
    """Run a step scan in hexapod z, trigger analysis to find the centre and
    move to the centre that is returned.

    Args:
        start_z (float): The start of the scan.
        end_z (float): The end of the scan.
        step_size (float): The distance between scan points. Must be positive, the
                direction of the scan is set by start_z and end_z. If the range is
                not a whole number of steps the scan stops at the last point before
                end_z.
        exposure_time (float): Exposure time of each frame.
        devices (GenericCollectionDevices, optional): The standard devices needed for
                the collection.
        hexapod (XYZStage, optional): The hexapod that is used to scan the sample.
        baseline_devices (list[StandardReadable] | None, optional): Any other devices to
                record metadata from. Defaults to None.
    """

    positions = _calculate_scan_positions(start_z, end_z, step_size)
    LOGGER.info(f"Centring scan will take data at {positions}")
    next_positions = iter(positions[1:])

    analysis_callback = TriggerAnalysisCallback(
        I15_1_ANALYSIS_URL,
        "sample_alignment_i15_1",
        beamline="i15-1",
        username=os.getenv("HELIOTRAPI_USERNAME"),
        password=os.getenv("HELIOTRAPI_PASSWORD"),
    )

    yield from bps.mv(
        hexapod.z,
        start_z,
        generic_collection_devices.tth,
        tth_angle,
    )

    def per_step() -> MsgGenerator[None]:
        yield from bps.create(name="hexapod")
        yield from bps.read(hexapod)
        yield from bps.save()
        next_z = next(next_positions, None)
        # No move after the last frame, the hexapod goes to the centre next
        if next_z is not None:
            yield from bps.mv(hexapod.z, next_z)

    yield from bpp.subs_wrapper(
        generic_per_step_collection(
            len(positions),
            exposure_time,
            per_step,
            generic_collection_devices,
            CentringScanType.CENTRING,
            baseline_devices,
            metadata=metadata,
        ),
        analysis_callback,
    )

    try:
        analysis_result = analysis_callback.wait_on_and_retrieve_result()
    except TimeoutError:
        destination = 0
        LOGGER.warning(
            f"Sample alignment analysis timed out or failed. Moving to {destination} "
            + "instead"
        )
        ret = CentreResult(analysis_result=None, actual_move=destination)

    else:
        centre = analysis_result.result["centre"]
        if not ((start_z < centre < end_z) or (start_z > centre > end_z)):
            destination = 0
            LOGGER.error(
                f"Analysis result {centre} is not within the bounds of the scan: "
                + f"{start_z, end_z}. Moving to {destination} instead"
            )

        else:
            LOGGER.info(f"Got {centre} from analysis, moving there now")
            destination = centre

        ret = CentreResult(analysis_result=analysis_result, actual_move=destination)

    yield from bps.mv(hexapod.z, destination)

    return ret


def _calculate_scan_positions(
    start_z: float, end_z: float, step_size: float
) -> list[float]:
    """Work out the absolute hexapod z positions to take data at.

    Data is taken at start_z and every step_size after it, up to and including
    end_z if it lies on a whole step (fence post counting).
    """
    if step_size <= 0:
        raise ValueError(f"step_size must be positive, got {step_size}")
    if start_z == end_z:
        raise ValueError(f"start_z and end_z must differ, both were {start_z}")

    scan_range = abs(end_z - start_z)
    whole_steps = math.floor(scan_range / step_size + STEP_TOLERANCE)
    if whole_steps == 0:
        raise ValueError(
            f"step_size {step_size} is larger than the scan range {scan_range}"
        )

    last_z = start_z + math.copysign(whole_steps * step_size, end_z - start_z)
    if not math.isclose(last_z, end_z, abs_tol=STEP_TOLERANCE):
        LOGGER.warning(
            f"Scan range {start_z} to {end_z} is not a whole number of {step_size} "
            + f"steps, last point will be {last_z}"
        )

    direction = math.copysign(1, end_z - start_z)
    positions = [start_z + direction * i * step_size for i in range(whole_steps + 1)]
    if math.isclose(positions[-1], end_z, abs_tol=STEP_TOLERANCE):
        # Avoid floating point error in the last point
        positions[-1] = end_z
    return positions
