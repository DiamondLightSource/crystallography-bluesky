from collections.abc import Callable
from enum import StrEnum
from typing import Any, TypeAlias

import bluesky.plan_stubs as bps
import bluesky.preprocessors as bpp
import pydantic
from bluesky.utils import MsgGenerator
from dodal.common import inject
from dodal.common.beamlines.beamline_utils import get_config_client
from dodal.devices.beamlines.i15_1.attenuators import FastAttenuator, SlowAttenuator
from dodal.devices.beamlines.i15_1.hexapod import Hexapod
from dodal.devices.beamlines.i15_1.laue import LaueMonochrometer
from dodal.devices.beamlines.i15_1.robot import Robot
from dodal.devices.synchrotron import Synchrotron
from dodal.devices.tetramm import SummingTetrammDetector
from dodal.devices.zebra.zebra import Zebra
from dodal.devices.zebra.zebra_controlled_shutter import OpenClose, ZebraFastShutter
from dodal.log import LOGGER
from ophyd_async.core import DetectorTrigger, SignalR, StandardReadable, TriggerInfo
from ophyd_async.epics.motor import Motor
from ophyd_async.fastcs.eiger import EigerDetector

from crystallography_bluesky.i15_1.plans.setup_zebra import (
    setup_zebra_for_software_triggering,
)

GEOMETRY_CALIBRATION_FILEPATH = (
    "/dls_sw/i15-1/software/daq_configuration/geometry/geometry_calibration.json"
)
I0_DEADTIME = 0.0001

devices = inject("")


# This is a copy of AuxiliaryScanType in the queue.
# Can unify once the i15-1 plugin lives here.
# https://github.com/DiamondLightSource/daq-queuing-service/issues/131
class AuxiliaryScanType(StrEnum):
    AIR = "Air"
    EMPTY_CAPILLARY = "Empty Capillary"
    STANDARD_SAMPLE = "Standard Sample"


class DataCollectionScanType(StrEnum):
    DATA_COLLECTION = "Data Collection"


class CentringScanType(StrEnum):
    CENTRING = "Centring"


ScanType: TypeAlias = DataCollectionScanType | CentringScanType | AuxiliaryScanType


@pydantic.dataclasses.dataclass(config={"arbitrary_types_allowed": True})
class GenericCollectionDevices:
    fastcs_eiger: EigerDetector
    i0: SummingTetrammDetector
    zebra: Zebra
    robot: Robot
    tth: Motor
    fast_shutter: ZebraFastShutter
    xtal: LaueMonochrometer
    fast_attenuator: FastAttenuator
    slow_attenuator: SlowAttenuator
    synchrotron: Synchrotron
    hexapod: Hexapod


def get_default_baseline_devices(
    all_devices: GenericCollectionDevices,
) -> list[StandardReadable | SignalR[Any]]:
    return [
        all_devices.robot,
        all_devices.xtal,
        all_devices.tth,
        all_devices.fast_attenuator,
        all_devices.slow_attenuator,
        all_devices.hexapod,
    ]


def get_geometry_calibration() -> str:
    config_client = get_config_client()
    return config_client.get_file_contents(
        GEOMETRY_CALIBRATION_FILEPATH,
        desired_return_type=str,
        reset_cached_result=True,
    )


def setup_and_teardown_collection(
    frames: int,
    exposure_time: float,
    devices: GenericCollectionDevices,
    collection: Callable[[], MsgGenerator[Any]],
    scan_type: ScanType,
    baseline_devices: list[StandardReadable | SignalR[Any]] | None = None,
    metadata: dict[str, Any] | None = None,
) -> MsgGenerator[None]:
    """Setup and tear down the eiger and i0 detectors for a collection. The specific
    collection performed (including triggering the detectors through the zebra) should
    be specified in the provided `collection`.

    Args:
        frames (int): Number of frames to capture
        exposure_time (float): Exposure time of each frame
        devices (GenericCollectionDevices): The standard devices needed for the
                collection
        collection (Callable[[], MsgGenerator]): The collection logic, including
                triggering the detetcors
        baseline_devices (list[StandardReadable] | None, optional): Any other devices to
                record metadata from. Defaults to None.
    """

    eiger_trigger_info = TriggerInfo(
        collections_per_event=frames,
        number_of_events=1,
        trigger=DetectorTrigger.EXTERNAL_EDGE,
        livetime=exposure_time,
    )

    i0_trigger_info = TriggerInfo(
        collections_per_event=frames,
        number_of_events=1,
        trigger=DetectorTrigger.EXTERNAL_EDGE,
        livetime=exposure_time,
        deadtime=I0_DEADTIME,
    )

    detectors = [devices.fastcs_eiger, devices.i0]
    metadata = metadata or {}
    metadata.update(
        {
            "detectors": [detector.name for detector in detectors],
            "scan_type": scan_type,
            "geometry_calibration": get_geometry_calibration(),
            "exposure_time_per_frame": exposure_time,
        }
    )
    if "sample" in metadata.keys():
        metadata["sample_info"] = metadata["sample"]
        del metadata["sample"]

    if "auxiliary_scans" in metadata.keys():
        for aux_scan in metadata["auxiliary_scans"].values():
            if "requires" in aux_scan.keys():
                LOGGER.info(
                    "Deleting 'requires' field from auxiliary scan in metadata as the"
                    + " nexus writer cannot handle lists"
                )
                del aux_scan["requires"]

    baseline_devices = baseline_devices or []
    LOGGER.info(f"Baseline devices: {baseline_devices}")

    def cleanup(*_) -> MsgGenerator[None]:
        # Close the shutter
        yield from bps.mv(devices.fast_shutter, OpenClose.CLOSE)
        # If we fail whilst the soft in is high we will end up immediately triggering
        # the detector on the next run
        yield from bps.abs_set(devices.zebra.inputs.soft_in_1, 0, wait=True)

    @bpp.stage_decorator(detectors)
    @bpp.baseline_decorator(baseline_devices)
    @bpp.run_decorator(md=metadata)
    @bpp.contingency_decorator(final_plan=cleanup)
    def inner_run() -> MsgGenerator[None]:
        LOGGER.info("Preparing eiger and i0")
        yield from bps.prepare(
            devices.fastcs_eiger, eiger_trigger_info, group="prepare"
        )
        yield from bps.prepare(devices.i0, i0_trigger_info, group="prepare")
        yield from bps.wait("prepare")

        yield from bps.declare_stream(*detectors, name="primary", collect=True)

        yield from bps.mv(devices.fast_shutter, OpenClose.OPEN)

        LOGGER.info("Kickoff eiger and i0")
        yield from bps.kickoff_all(*detectors, wait=True)

        yield from collection()

        LOGGER.info("Completing Capture")
        yield from bps.complete_all(*detectors, wait=True)

        LOGGER.info("Collecting")
        yield from bps.collect(*detectors, return_payload=False, name="primary")

    yield from inner_run()


def generic_per_step_collection(
    frames: int,
    exposure_time: float,
    per_step: Callable[[], MsgGenerator[Any]],
    devices: GenericCollectionDevices,
    scan_type: ScanType,
    baseline_devices: list[StandardReadable] | None = None,
    metadata: dict[str, Any] | None = None,
) -> MsgGenerator[None]:
    """Take a collection with the eiger and i0 detectors. Metadata from the robot
    spinner, tth, and any other baseline devices will be added to the nexus file.
    The plan provided in `per_step` is what will be run for each scan point, after
    the detector has been triggered.

    Args:
        frames (int): Number of frames to capture
        exposure_time (float): Exposure time of each frame
        per_step (Callable[[], MsgGenerator]): The plan to run after each frame has been
                taken.
        devices (GenericCollectionDevices): The standard devices needed for the
                collection
        baseline_devices (list[StandardReadable] | None, optional): Any other devices to
                record metadata from. Defaults to None.
    """

    yield from setup_zebra_for_software_triggering(devices.zebra)

    def software_triggered_collection() -> MsgGenerator[None]:
        LOGGER.info(f"Triggering i0 and eiger {frames} times")
        for _ in range(frames):
            yield from bps.create(name="synchrotron")
            yield from bps.read(devices.synchrotron)
            yield from bps.save()
            yield from bps.abs_set(devices.zebra.inputs.soft_in_1, 1, wait=True)
            yield from bps.sleep(exposure_time)
            yield from bps.abs_set(devices.zebra.inputs.soft_in_1, 0, wait=True)
            yield from per_step()

    all_baseline_devices = get_default_baseline_devices(devices) + (
        baseline_devices or []
    )

    yield from setup_and_teardown_collection(
        frames=frames,
        exposure_time=exposure_time,
        devices=devices,
        collection=software_triggered_collection,
        scan_type=scan_type,
        baseline_devices=all_baseline_devices,
        metadata=metadata,
    )
