import json
import logging
from collections.abc import Callable
from datetime import datetime
from typing import Any
from unittest.mock import MagicMock, patch

import bluesky.plan_stubs as bps
import bluesky.preprocessors as bpp
import pytest
from bluesky.run_engine import RunEngine, RunEngineResult
from bluesky.simulators import RunEngineSimulator, assert_message_and_return_remaining
from bluesky.utils import MsgGenerator
from dodal.devices.motors import XYZStage
from heliotrapi.models import AnalysisResult
from ophyd_async.core import callback_on_mock_put, get_mock_put, set_mock_value
from ophyd_async.epics.motor import Motor
from pytest import LogCaptureFixture

from crystallography_bluesky.i15_1.plans.centre_sample import (
    DEFAULT_CENTRING_TTH_ANGLE,
    CentreResult,
    centre_sample,
)
from crystallography_bluesky.i15_1.plans.generic_collection import (
    GenericCollectionDevices,
)


@pytest.fixture
def mock_analysis_callback():
    with patch(
        "crystallography_bluesky.i15_1.plans.centre_sample.TriggerAnalysisCallback"
    ) as patch_analysis_callback:
        instance = patch_analysis_callback.return_value
        instance.wait_on_and_retrieve_result.return_value = AnalysisResult(
            result={"centre": 15}, status="completed", analysis_name="centring"
        )
        yield patch_analysis_callback


@pytest.fixture
def mock_analysis_client():
    with patch(
        "crystallography_bluesky.i15_1.callbacks.analysis_callback.AnalysisClient"
    ) as mock_analysis_client_cls:
        mock_analysis_client_cls.return_value = (mock_client := MagicMock())
        mock_client.get_request_id_result.return_value = AnalysisResult(
            analysis_name="fake_sample_alignment_i15_1",
            result={"centre": 17},
            status="completed",
            created_at=datetime(2026, 10, 20, 14, 35, 46, 96041),
        )

        yield mock_client


def test_centre_sample_plan_makes_expected_calls(
    mock_analysis_callback: MagicMock,
    common_collection_devices: GenericCollectionDevices,
    hexapod: XYZStage,
):
    run_engine = RunEngineSimulator()
    msgs = run_engine.simulate_plan(
        centre_sample(
            9,
            20,
            1,
            0.01,
            common_collection_devices,
            hexapod,
            metadata={"some": "metadata"},
        )
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "set" and msg.obj.name == "hexapod-z" and msg.args == (9,)
        ),
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "set"
            and msg.obj.name == "tth"
            and msg.args == (DEFAULT_CENTRING_TTH_ANGLE,)
        ),
    )

    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "set"
            and msg.obj.name == "fastcs-eiger-detector-ntrigger"
            and msg.args[0] == 12
        ),
    )

    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: msg.command == "stage" and msg.obj.name == "fastcs-eiger",
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: msg.command == "stage" and msg.obj.name == "i0",
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "open_run"
            and msg.kwargs
            == {
                "some": "metadata",
                "detectors": ["fastcs-eiger", "i0"],
                "scan_type": "Centring",
                "exposure_time_per_frame": 0.01,
                "geometry_calibration": json.dumps(
                    {
                        "content": "Goniometer calibration v2",
                        "detector": "Eiger2 CdTe 500k",
                        "param": [0.25197546889062006],
                        "param_names": ["dist"],
                    }
                ),
            }
        ),
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "declare_stream" and msg.kwargs["name"] == "baseline"
        ),
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "read"
            and msg.obj is common_collection_devices.robot
            and msg.args
            == (
                common_collection_devices.xtal,
                common_collection_devices.tth,
                common_collection_devices.fast_attenuator,
                common_collection_devices.slow_attenuator,
                common_collection_devices.hexapod,
            )
        ),
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "prepare" and msg.obj.name == "fastcs-eiger"
        ),
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: msg.command == "prepare" and msg.obj.name == "i0",
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "declare_stream" and msg.kwargs["name"] == "primary"
        ),
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "kickoff" and msg.obj.name == "fastcs-eiger"
        ),
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: msg.command == "kickoff" and msg.obj.name == "i0",
    )

    for _ in range(12):
        msgs = assert_message_and_return_remaining(
            msgs,
            predicate=lambda msg: (
                msg.command == "set"
                and msg.obj.name == "zebra-inputs-soft_in_1"
                and msg.args[0] == 1
            ),
        )
        msgs = assert_message_and_return_remaining(
            msgs,
            predicate=lambda msg: msg.command == "read" and msg.obj.name == "hexapod",
        )
        # Needs https://github.com/DiamondLightSource/crystallography-bluesky/issues/78
        # to test better as all moves are relative
        msgs = assert_message_and_return_remaining(
            msgs,
            predicate=lambda msg: (
                msg.command == "set"
                and msg.obj.name == "hexapod-z"
                and msg.args[0] == 1.0
            ),
        )

    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "complete" and msg.obj.name == "fastcs-eiger"
        ),
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: msg.command == "complete" and msg.obj.name == "i0",
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: msg.command == "collect",
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "read"
            and msg.obj is common_collection_devices.robot
            and msg.args
            == (
                common_collection_devices.xtal,
                common_collection_devices.tth,
                common_collection_devices.fast_attenuator,
                common_collection_devices.slow_attenuator,
                common_collection_devices.hexapod,
            )
        ),
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: msg.command == "close_run",
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: msg.command == "unstage" and msg.obj.name == "i0",
    )
    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "unstage" and msg.obj.name == "fastcs-eiger"
        ),
    )


def test_centre_sample_moved_to_start_before_stage(
    mock_analysis_callback: MagicMock,
    common_collection_devices: GenericCollectionDevices,
    hexapod: XYZStage,
):
    run_engine = RunEngineSimulator()
    msgs = run_engine.simulate_plan(
        centre_sample(10, 20, 1, 0.01, common_collection_devices, hexapod)
    )

    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: (
            msg.command == "set" and msg.obj.name == "hexapod-z" and msg.args[0] == 10
        ),
    )

    msgs = assert_message_and_return_remaining(
        msgs,
        predicate=lambda msg: msg.command == "stage" and msg.obj.name == "fastcs-eiger",
    )


@patch("crystallography_bluesky.i15_1.plans.centre_sample.generic_per_step_collection")
def test_centre_sample_calls_analysis_and_retrieves_and_returns_result(
    mock_generic_collection: MagicMock,
    mock_analysis_client: MagicMock,
    hexapod: XYZStage,
    blueapi_run_engine: RunEngine,
    tth: Motor,
):
    generic_collection_devices = MagicMock()
    generic_collection_devices.tth = tth

    @bpp.run_decorator()
    def my_plan(*_, **__: Any) -> MsgGenerator[None]:
        yield from bps.null()

    mock_generic_collection.side_effect = my_plan
    result = blueapi_run_engine(
        centre_sample(10, 20, 1, 0.01, generic_collection_devices, hexapod)
    )

    mock_analysis_client.submit.assert_called_once()
    mock_analysis_client.get_request_id_result.assert_called_once()
    assert isinstance(result, RunEngineResult)
    assert isinstance(result.plan_result, CentreResult)
    analysis_result = result.plan_result.analysis_result
    assert analysis_result
    assert analysis_result.status == "completed"
    assert analysis_result.analysis_name == "fake_sample_alignment_i15_1"
    assert analysis_result.result == {"centre": 17}


@patch("crystallography_bluesky.i15_1.plans.centre_sample.generic_per_step_collection")
def test_centre_sample_moves_to_analysis_result(
    mock_generic_collection: MagicMock,
    mock_analysis_client: MagicMock,
    hexapod: XYZStage,
    blueapi_run_engine: RunEngine,
    tth: Motor,
):
    generic_collection_devices = MagicMock()
    generic_collection_devices.tth = tth

    @bpp.run_decorator()
    def my_plan(*_, **__: Any) -> MsgGenerator[None]:
        yield from bps.null()

    mock_generic_collection.side_effect = my_plan
    blueapi_run_engine(
        centre_sample(10, 20, 1, 0.01, generic_collection_devices, hexapod)
    )

    get_mock_put(hexapod.z.user_setpoint).assert_awaited_with(17)


@patch("crystallography_bluesky.i15_1.plans.centre_sample.generic_per_step_collection")
def test_if_result_out_of_bounds_of_scan_then_centre_sample_warns_and_moves_to_0(
    mock_generic_collection: MagicMock,
    mock_analysis_client: MagicMock,
    hexapod: XYZStage,
    blueapi_run_engine: RunEngine,
    tth: Motor,
    caplog: LogCaptureFixture,
):
    generic_collection_devices = MagicMock()
    generic_collection_devices.tth = tth

    mock_analysis_client.get_request_id_result.return_value.result = {"centre": 21}

    @bpp.run_decorator()
    def my_plan(*_, **__: Any) -> MsgGenerator[None]:
        yield from bps.null()

    mock_generic_collection.side_effect = my_plan
    with caplog.at_level(logging.ERROR):
        result = blueapi_run_engine(
            centre_sample(10, 20, 1, 0.01, generic_collection_devices, hexapod)
        )

    get_mock_put(hexapod.z.user_setpoint).assert_awaited_with(0)
    assert (
        "Analysis result 21 is not within the bounds of the scan: (10, 20). "
        + "Moving to 0 instead"
        in caplog.text
    )
    assert isinstance(result, RunEngineResult)
    assert isinstance(result.plan_result, CentreResult)
    assert result.plan_result.analysis_result
    assert result.plan_result.analysis_result.result == {"centre": 21}
    assert result.plan_result.actual_move == 0.0


@patch("crystallography_bluesky.i15_1.plans.centre_sample.generic_per_step_collection")
def test_if_analysis_fails_then_centre_sample_warns_and_moves_to_0(
    mock_generic_collection: MagicMock,
    mock_analysis_client: MagicMock,
    hexapod: XYZStage,
    blueapi_run_engine: RunEngine,
    tth: Motor,
    caplog: LogCaptureFixture,
):
    generic_collection_devices = MagicMock()
    generic_collection_devices.tth = tth

    mock_analysis_client.get_request_id_result.side_effect = TimeoutError

    @bpp.run_decorator()
    def my_plan(*_, **__: Any) -> MsgGenerator[None]:
        yield from bps.null()

    mock_generic_collection.side_effect = my_plan
    with caplog.at_level(logging.WARNING):
        result = blueapi_run_engine(
            centre_sample(10, 20, 1, 0.01, generic_collection_devices, hexapod)
        )

    get_mock_put(hexapod.z.user_setpoint).assert_awaited_with(0)
    assert (
        "Sample alignment analysis timed out or failed. Moving to 0 instead"
        in caplog.text
    )
    assert isinstance(result, RunEngineResult)
    assert isinstance(result.plan_result, CentreResult)
    assert result.plan_result == CentreResult(analysis_result=None, actual_move=0)


@pytest.mark.parametrize("start_z, end_z", [(0, 20), (20, 0)])
@pytest.mark.parametrize("centre", [0.001, 5, 10, 15.5, 19.999])
@patch("crystallography_bluesky.i15_1.plans.centre_sample.generic_per_step_collection")
def test_centre_sample_from_0_to_20_moves_to_centre_within_bounds(
    mock_generic_collection: MagicMock,
    mock_analysis_client: MagicMock,
    hexapod: XYZStage,
    blueapi_run_engine: RunEngine,
    tth: Motor,
    start_z: float,
    end_z: float,
    centre: float,
):
    generic_collection_devices = MagicMock()
    generic_collection_devices.tth = tth

    mock_analysis_client.get_request_id_result.return_value.result = {"centre": centre}

    @bpp.run_decorator()
    def my_plan(*_, **__: Any) -> MsgGenerator[None]:
        yield from bps.null()

    mock_generic_collection.side_effect = my_plan
    result = blueapi_run_engine(
        centre_sample(start_z, end_z, 1, 0.01, generic_collection_devices, hexapod)
    )

    get_mock_put(hexapod.z.user_setpoint).assert_awaited_with(centre)
    assert isinstance(result, RunEngineResult)
    assert isinstance(result.plan_result, CentreResult)
    assert result.plan_result.actual_move == centre


@pytest.mark.parametrize("start_z, end_z", [(0, 20), (20, 0)])
@pytest.mark.parametrize("centre", [-1, 0, 20, 21])
@patch("crystallography_bluesky.i15_1.plans.centre_sample.generic_per_step_collection")
def test_centre_sample_from_0_to_20_moves_to_0_if_centre_not_strictly_within_bounds(
    mock_generic_collection: MagicMock,
    mock_analysis_client: MagicMock,
    hexapod: XYZStage,
    blueapi_run_engine: RunEngine,
    tth: Motor,
    caplog: LogCaptureFixture,
    start_z: float,
    end_z: float,
    centre: float,
):
    generic_collection_devices = MagicMock()
    generic_collection_devices.tth = tth

    mock_analysis_client.get_request_id_result.return_value.result = {"centre": centre}

    @bpp.run_decorator()
    def my_plan(*_, **__: Any) -> MsgGenerator[None]:
        yield from bps.null()

    mock_generic_collection.side_effect = my_plan
    with caplog.at_level(logging.ERROR):
        result = blueapi_run_engine(
            centre_sample(start_z, end_z, 1, 0.01, generic_collection_devices, hexapod)
        )

    get_mock_put(hexapod.z.user_setpoint).assert_awaited_with(0)
    assert (
        f"Analysis result {centre} is not within the bounds of the scan: "
        + f"{start_z, end_z}. Moving to 0 instead"
        in caplog.text
    )
    assert isinstance(result, RunEngineResult)
    assert isinstance(result.plan_result, CentreResult)
    assert result.plan_result.actual_move == 0


def _run_centre_sample_recording_hexapod_positions(
    mock_generic_collection: MagicMock,
    hexapod: XYZStage,
    run_engine: RunEngine,
    tth: Motor,
    start_z: float,
    end_z: float,
    step_size: float,
) -> list[float]:
    """Run centre_sample with the detector collection replaced by a plan that just
    calls per_step once per frame, and return the hexapod z position each time the
    hexapod was read.
    """
    generic_collection_devices = MagicMock()
    generic_collection_devices.tth = tth

    # Make the mock hexapod z readback follow its setpoint so relative moves
    # accumulate into real absolute positions
    def follow_setpoint(value: float) -> None:
        set_mock_value(hexapod.z.user_readback, value)

    callback_on_mock_put(hexapod.z.user_setpoint, follow_setpoint)

    @bpp.run_decorator()
    def run_per_step_for_each_frame(
        frames: int,
        _: float,
        per_step: Callable[[], MsgGenerator[None]],
        *__: Any,
        **___: Any,
    ) -> MsgGenerator[None]:
        for _ in range(frames):
            yield from per_step()

    mock_generic_collection.side_effect = run_per_step_for_each_frame

    hexapod_descriptors: set[str] = set()
    positions_read: list[float] = []

    def record_hexapod_positions(name: str, doc: dict[str, Any]):
        if name == "descriptor" and doc["name"] == "hexapod":
            hexapod_descriptors.add(doc["uid"])
        elif name == "event" and doc["descriptor"] in hexapod_descriptors:
            positions_read.append(doc["data"]["hexapod-z"])

    run_engine.subscribe(record_hexapod_positions)
    run_engine(
        centre_sample(
            start_z, end_z, step_size, 0.01, generic_collection_devices, hexapod
        )
    )
    return positions_read


@pytest.mark.parametrize(
    "start_z, end_z, expected_positions, final_step_position",
    [
        (0, 20, [float(z) for z in range(0, 21)], 21),
        (20, 0, [float(z) for z in range(20, -1, -1)], -1),
    ],
)
@patch("crystallography_bluesky.i15_1.plans.centre_sample.generic_per_step_collection")
def test_centre_sample_from_0_to_20_reads_hexapod_at_expected_absolute_positions(
    mock_generic_collection: MagicMock,
    mock_analysis_client: MagicMock,
    hexapod: XYZStage,
    blueapi_run_engine: RunEngine,
    tth: Motor,
    start_z: float,
    end_z: float,
    expected_positions: list[float],
    final_step_position: float,
):
    positions_read = _run_centre_sample_recording_hexapod_positions(
        mock_generic_collection, hexapod, blueapi_run_engine, tth, start_z, end_z, 1
    )

    assert positions_read == pytest.approx(expected_positions)

    setpoints = [
        call.args[0] for call in get_mock_put(hexapod.z.user_setpoint).call_args_list
    ]
    # Moved to the start, stepped through the scan (the step after the last frame
    # goes one step past the end), then moved to the analysed centre of 17
    assert setpoints == pytest.approx(
        [start_z, *expected_positions[1:], final_step_position, 17]
    )


@pytest.mark.parametrize(
    "start_z, end_z, step_size, expected_positions",
    [
        (0, 20, 5, [0.0, 5.0, 10.0, 15.0, 20.0]),
        (20, 0, 5, [20.0, 15.0, 10.0, 5.0, 0.0]),
        (0, 1, 0.1, [round(0.1 * i, 10) for i in range(11)]),
        (-2, 2, 2, [-2.0, 0.0, 2.0]),
        # Not a whole number of steps so stops at the last point before the end
        (0, 20, 3, [0.0, 3.0, 6.0, 9.0, 12.0, 15.0, 18.0]),
        (20, 0, 3, [20.0, 17.0, 14.0, 11.0, 8.0, 5.0, 2.0]),
    ],
)
@patch("crystallography_bluesky.i15_1.plans.centre_sample.generic_per_step_collection")
def test_centre_sample_reads_hexapod_every_step_size_from_start(
    mock_generic_collection: MagicMock,
    mock_analysis_client: MagicMock,
    hexapod: XYZStage,
    blueapi_run_engine: RunEngine,
    tth: Motor,
    start_z: float,
    end_z: float,
    step_size: float,
    expected_positions: list[float],
):
    positions_read = _run_centre_sample_recording_hexapod_positions(
        mock_generic_collection,
        hexapod,
        blueapi_run_engine,
        tth,
        start_z,
        end_z,
        step_size,
    )

    assert mock_generic_collection.call_args.args[0] == len(expected_positions)
    assert positions_read == pytest.approx(expected_positions)


@patch("crystallography_bluesky.i15_1.plans.centre_sample.generic_per_step_collection")
def test_centre_sample_warns_if_range_not_whole_number_of_steps(
    mock_generic_collection: MagicMock,
    mock_analysis_client: MagicMock,
    hexapod: XYZStage,
    blueapi_run_engine: RunEngine,
    tth: Motor,
    caplog: LogCaptureFixture,
):
    generic_collection_devices = MagicMock()
    generic_collection_devices.tth = tth

    @bpp.run_decorator()
    def my_plan(*_, **__: Any) -> MsgGenerator[None]:
        yield from bps.null()

    mock_generic_collection.side_effect = my_plan
    with caplog.at_level(logging.WARNING):
        blueapi_run_engine(
            centre_sample(0, 20, 3, 0.01, generic_collection_devices, hexapod)
        )

    assert (
        "Scan range 0 to 20 is not a whole number of 3 steps, last point will be 18"
        in caplog.text
    )


@pytest.mark.parametrize("step_size", [0.1, 0.5, 1, 2.5, 10, 20])
@patch("crystallography_bluesky.i15_1.plans.centre_sample.generic_per_step_collection")
def test_centre_sample_does_not_warn_if_range_is_whole_number_of_steps(
    mock_generic_collection: MagicMock,
    mock_analysis_client: MagicMock,
    hexapod: XYZStage,
    blueapi_run_engine: RunEngine,
    tth: Motor,
    caplog: LogCaptureFixture,
    step_size: float,
):
    generic_collection_devices = MagicMock()
    generic_collection_devices.tth = tth

    @bpp.run_decorator()
    def my_plan(*_, **__: Any) -> MsgGenerator[None]:
        yield from bps.null()

    mock_generic_collection.side_effect = my_plan
    with caplog.at_level(logging.WARNING):
        blueapi_run_engine(
            centre_sample(0, 20, step_size, 0.01, generic_collection_devices, hexapod)
        )

    assert "not a whole number" not in caplog.text


@pytest.mark.parametrize(
    "start_z, end_z, step_size, error",
    [
        (0, 20, 0, "step_size must be positive, got 0"),
        (0, 20, -1, "step_size must be positive, got -1"),
        (10, 10, 1, "start_z and end_z must differ, both were 10"),
        (0, 20, 21, "step_size 21 is larger than the scan range 20"),
    ],
)
def test_centre_sample_rejects_invalid_step_size_before_moving_anything(
    common_collection_devices: GenericCollectionDevices,
    hexapod: XYZStage,
    start_z: float,
    end_z: float,
    step_size: float,
    error: str,
):
    plan = centre_sample(
        start_z, end_z, step_size, 0.01, common_collection_devices, hexapod
    )

    with pytest.raises(ValueError, match=error):
        next(plan)
