import json
from pathlib import Path
from typing import Any, Literal
from unittest.mock import MagicMock

import pytest
from bluesky import RunEngine
from daq_config_server.client import ConfigClient
from daq_config_server.models.i15_1 import TemperatureControllerParams
from daq_config_server.models.i15_1.beamline_parameters import (
    BeamlineParameters as I151BeamlineParameters,
)
from daq_config_server.models.i15_1.beamline_parameters import WaitForBeamParameters
from daq_config_server.models.i15_1.collection_specification import (
    CollectionSpecification,
    SpecificationPerPosition,
)
from daq_config_server.testing import MockServerResponse
from dodal.common.beamlines.beamline_utils import (
    clear_config_client,
    set_config_client,
)
from dodal.devices.beamlines.i15_1.attenuators import FastAttenuator, SlowAttenuator
from dodal.devices.beamlines.i15_1.beam_health import BeamHealth
from dodal.devices.beamlines.i15_1.blower import Blower
from dodal.devices.beamlines.i15_1.cobra import Cobra
from dodal.devices.beamlines.i15_1.hexapod import Hexapod
from dodal.devices.beamlines.i15_1.laue import LaueMonochrometer
from dodal.devices.beamlines.i15_1.robot import Robot
from dodal.devices.synchrotron import Synchrotron
from dodal.devices.tetramm import SummingTetrammDetector
from dodal.devices.zebra.zebra import Zebra, ZebraMapping
from dodal.devices.zebra.zebra_constants_mapping import ZebraOutputs
from dodal.devices.zebra.zebra_controlled_shutter import ZebraFastShutter
from ophyd_async.core import StaticFilenameProvider, StaticPathProvider, init_devices
from ophyd_async.epics.motor import Motor
from ophyd_async.fastcs.eiger import EigerDetector

from crystallography_bluesky.i15_1.plans.generic_collection import (
    GEOMETRY_CALIBRATION_FILEPATH,
    GenericCollectionDevices,
)
from crystallography_bluesky.i15_1.plans.single_temperature_collection import (
    BASE_COLLECTION_SPEC_FILEPATH,
)
from crystallography_bluesky.i15_1.plans.wait_for_beam import (
    BEAMLINE_PARAMETERS_CONFIG_PATH,
)


@pytest.fixture
def run_engine():
    return RunEngine()


@pytest.fixture
def path_provider() -> StaticPathProvider:
    return StaticPathProvider(StaticFilenameProvider(""), Path(""))


@pytest.fixture
async def i0(path_provider: StaticPathProvider) -> SummingTetrammDetector:
    async with init_devices(mock=True):
        i0 = SummingTetrammDetector(
            "",
            path_provider,
            name="i0",
        )
    return i0


@pytest.fixture
async def zebra() -> Zebra:
    async with init_devices(mock=True):
        zebra = Zebra(
            ZebraMapping(outputs=ZebraOutputs(LVDS_EIGER=3, TTL_I0=2)),
            "",
            "zebra",
        )
    return zebra


@pytest.fixture
async def robot() -> Robot:
    async with init_devices(mock=True):
        robot = Robot("", "")

    return robot


@pytest.fixture
async def tth() -> Motor:
    async with init_devices(mock=True):
        tth = Motor("", "")

    return tth


@pytest.fixture
async def slow_attenuator() -> SlowAttenuator:
    async with init_devices(mock=True):
        slow_attenuator = SlowAttenuator("", "")

    return slow_attenuator


@pytest.fixture
async def fast_attenuator() -> FastAttenuator:
    async with init_devices(mock=True):
        fast_attenuator = FastAttenuator("", "")

    return fast_attenuator


@pytest.fixture
async def eiger(path_provider: StaticPathProvider) -> EigerDetector:
    async with init_devices(mock=True):
        eiger = EigerDetector(
            name="fastcs-eiger",
            prefix="",
            path_provider=path_provider,
        )
    return eiger


@pytest.fixture
async def fast_shutter() -> ZebraFastShutter:
    async with init_devices(mock=True):
        zebra_fast_shutter = ZebraFastShutter("", "", "fast_shutter")
    return zebra_fast_shutter


@pytest.fixture
async def hexapod() -> Hexapod:
    async with init_devices(mock=True):
        hexapod = Hexapod("", "")
    return hexapod


@pytest.fixture
async def xtal() -> LaueMonochrometer:
    async with init_devices(mock=True):
        xtal = LaueMonochrometer("", ConfigClient.from_url(""), "")
    return xtal


@pytest.fixture
async def synchrotron() -> Synchrotron:
    async with init_devices(mock=True):
        synchrotron = Synchrotron()
    return synchrotron


@pytest.fixture
async def beam_health() -> BeamHealth:
    async with init_devices(mock=True):
        beam_health = BeamHealth("")
    return beam_health


@pytest.fixture
async def common_collection_devices(
    eiger: EigerDetector,
    i0: SummingTetrammDetector,
    zebra: Zebra,
    robot: Robot,
    tth: Motor,
    fast_shutter: ZebraFastShutter,
    xtal: LaueMonochrometer,
    slow_attenuator: SlowAttenuator,
    fast_attenuator: FastAttenuator,
    synchrotron: Synchrotron,
    hexapod: Hexapod,
) -> GenericCollectionDevices:
    return GenericCollectionDevices(
        eiger,
        i0,
        zebra,
        robot,
        tth,
        fast_shutter,
        xtal,
        fast_attenuator,
        slow_attenuator,
        synchrotron,
        hexapod,
    )


@pytest.fixture
async def blower() -> Blower:
    """Blower device for testing."""
    async with init_devices(mock=True):
        blower = Blower("", "", "", ConfigClient.from_url(""), "")

    def mock_config():
        return TemperatureControllerParams(
            beam_position=40.7,
            safe_position=6.0,
            settle_time=0,
            tolerance=5.0,
            units="C",
            ramp_units="/min",
            use_calibration=True,
            use_fast_cool=None,
            calibration_file="blower_cal_10_03_2026.txt",
        )

    blower.get_config = mock_config
    return blower


@pytest.fixture
async def cobra() -> Cobra:
    async with init_devices(mock=True):
        cobra = Cobra("", ConfigClient.from_url(""), "")

    def mock_config():
        return TemperatureControllerParams(
            beam_position=400.5,
            safe_position=5.0,
            settle_time=600,
            tolerance=5.0,
            units="K",
            ramp_units="/h",
            use_calibration=True,
            use_fast_cool=True,
            calibration_file="cobra_calibration_2025-09-11.txt",
        )

    cobra.get_config = mock_config
    return cobra


@pytest.fixture
def positions_to_spec():
    return {
        10: (0.05, 0.001, "IN"),
        20: (0.05, 0.01, "IN"),
        30: (0.1, 0.1, "IN"),
        40: (0.2, 10, "OUT"),
        50: (0.3, 50, "OUT"),
        60: (0.3, 100, "OUT"),
    }


@pytest.fixture
def collection_spec(
    positions_to_spec: dict[int, tuple[float, float, Literal["IN", "OUT"]]],
):
    return CollectionSpecification(
        tth_angle_to_specification={
            pos: SpecificationPerPosition(
                exposure_time=spec[0],
                slow_attenuator_transmission=spec[1],
                fast_attenuator_position=spec[2],
            )
            for pos, spec in positions_to_spec.items()
        }
    )


@pytest.fixture
def geometry_calibration() -> str:
    return json.dumps(
        {
            # Example - a real one looks very different
            "content": "Goniometer calibration v2",
            "detector": "Eiger2 CdTe 500k",
            "param": [0.25197546889062006],
            "param_names": ["dist"],
        }
    )


@pytest.fixture
def blueapi_run_engine():
    # This adds the info the blueapi will add in prod
    run_engine = RunEngine(call_returns_result=True)
    run_engine.md["data_session_directory"] = "/dls/i15-1/data/2026/cm44163-3"
    run_engine.md["scan_file"] = "i15-1-95557"
    return run_engine


@pytest.fixture
def beamline_params() -> I151BeamlineParameters:
    return I151BeamlineParameters(
        blower_mounted=True,
        cobra_mounted=False,
        wait_for_beam_params=WaitForBeamParameters(
            time_before_alert_s=60,
            wait_after_beam_return_s=300,
        ),
    )


@pytest.fixture
def mock_config(
    beamline_params: I151BeamlineParameters,
    geometry_calibration: str,
    collection_spec: CollectionSpecification,
):
    return {
        BEAMLINE_PARAMETERS_CONFIG_PATH: beamline_params,
        GEOMETRY_CALIBRATION_FILEPATH: geometry_calibration,
        f"{BASE_COLLECTION_SPEC_FILEPATH}.txt": collection_spec,
        f"{BASE_COLLECTION_SPEC_FILEPATH}_25_q_max.txt": collection_spec,
        f"{BASE_COLLECTION_SPEC_FILEPATH}_30_q_max.txt": collection_spec,
        f"{BASE_COLLECTION_SPEC_FILEPATH}_35_q_max.txt": collection_spec,
        f"{BASE_COLLECTION_SPEC_FILEPATH}_40_q_max.txt": collection_spec,
    }


@pytest.fixture(autouse=True)
def mock_config_client(mock_config: dict[str, Any]):
    config_client = ConfigClient(server_response=MockServerResponse(mock_config))
    config_client.get_file_contents = MagicMock(wraps=config_client.get_file_contents)
    set_config_client(config_client)
    yield config_client
    clear_config_client()
