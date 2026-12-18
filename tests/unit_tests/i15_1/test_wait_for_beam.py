from typing import Any
from unittest.mock import patch

import bluesky.plan_stubs as bps
from bluesky import RunEngine
from bluesky.simulators import RunEngineSimulator
from bluesky.utils import MsgGenerator
from dodal.devices.beamlines.i15_1.beam_health import BeamHealth
from ophyd_async.core import set_mock_value
from pytest import LogCaptureFixture

from crystallography_bluesky.i15_1.plans import wait_for_beam


def test_wait_for_beam_returns_immediately_if_beam_is_healthy(
    beam_health: BeamHealth,
):
    set_mock_value(beam_health._healthy, 1.0)
    run_engine = RunEngine()
    with patch(
        "crystallography_bluesky.i15_1.plans.wait_for_beam.bps.sleep"
    ) as mock_sleep:
        run_engine(wait_for_beam(beam_health))
    mock_sleep.assert_not_called()


def test_wait_for_beam_waits_until_beam_healthy_to_return(
    beam_health: BeamHealth,
):
    i = 0

    def _mock_sleep(*_, **__: dict[str, Any]) -> MsgGenerator[None]:
        nonlocal i
        yield from bps.null()
        i += 1
        if i == 10:
            set_mock_value(beam_health._healthy, 1.0)

    run_engine = RunEngine()
    with patch(
        "crystallography_bluesky.i15_1.plans.wait_for_beam.bps.sleep",
        side_effect=_mock_sleep,
    ) as mock_sleep:
        run_engine(wait_for_beam(beam_health))
    assert mock_sleep.call_count == 10


def test_wait_for_beam_does_not_alert_if_beam_unhealthy_for_under_60s(
    beam_health: BeamHealth,
):

    def _mock_rd(value: bool) -> MsgGenerator[bool]:
        yield from ()
        return value

    run_engine = RunEngineSimulator()
    with (
        patch(
            "crystallography_bluesky.i15_1.plans.wait_for_beam.bps.rd",
            side_effect=[_mock_rd(False), _mock_rd(True)],
        ),
        patch("crystallography_bluesky.log_utils.notify") as mock_notify,
        patch(
            "crystallography_bluesky.i15_1.plans.wait_for_beam.time.monotonic",
            side_effect=[0, 10, 20],
        ) as mock_time,
    ):
        run_engine.simulate_plan(wait_for_beam(beam_health))

    mock_notify.assert_not_called()
    assert mock_time.call_count == 3


def test_wait_for_beam_alerts_once_if_beam_unhealthy_for_over_60s_and_when_plan_ends(
    beam_health: BeamHealth,
):

    def _mock_rd(value: bool) -> MsgGenerator[bool]:
        yield from ()
        return value

    def _mock_sleep(*_, **__: dict[str, Any]) -> MsgGenerator[None]:
        yield from bps.null()

    run_engine = RunEngineSimulator()
    with (
        patch(
            "crystallography_bluesky.i15_1.plans.wait_for_beam.bps.rd",
            side_effect=[
                _mock_rd(False),
                _mock_rd(False),
                _mock_rd(True),
                _mock_rd(True),
            ],
        ),
        patch(
            "crystallography_bluesky.i15_1.plans.wait_for_beam.notify"
        ) as mock_notify,
        patch(
            "crystallography_bluesky.i15_1.plans.wait_for_beam.bps.sleep",
            side_effect=_mock_sleep,
        ) as mock_sleep,
        patch(
            "crystallography_bluesky.i15_1.plans.wait_for_beam.time.monotonic",
            side_effect=[0, 60, 70, 80],
        ) as mock_time,
    ):
        run_engine.simulate_plan(wait_for_beam(beam_health))

    assert mock_notify.call_count == 2
    assert mock_time.call_count == 4
    mock_sleep.assert_called_with(300)


def test_wait_for_beam_if_after_wait_beam_not_healthy_wait_until_beam_healthy_to_return(
    beam_health: BeamHealth, caplog: LogCaptureFixture
):

    def _mock_rd(value: bool) -> MsgGenerator[bool]:
        yield from ()
        return value

    def _mock_sleep(*_, **__: dict[str, Any]) -> MsgGenerator[None]:
        yield from bps.null()

    run_engine = RunEngineSimulator()
    with (
        patch(
            "crystallography_bluesky.i15_1.plans.wait_for_beam.bps.rd",
            side_effect=[
                _mock_rd(False),
                _mock_rd(True),
                _mock_rd(False),
                _mock_rd(True),
                _mock_rd(True),
            ],
        ) as mock_rd,
        patch(
            "crystallography_bluesky.i15_1.plans.wait_for_beam.notify"
        ) as mock_notify,
        patch(
            "crystallography_bluesky.i15_1.plans.wait_for_beam.bps.sleep",
            side_effect=_mock_sleep,
        ) as mock_sleep,
        patch(
            "crystallography_bluesky.i15_1.plans.wait_for_beam.time.monotonic",
            side_effect=[0, 60.34324, 70.150806, 80.214234, 90.21424],
        ) as mock_time,
    ):
        run_engine.simulate_plan(wait_for_beam(beam_health))

    assert mock_notify.call_count == 2
    assert mock_time.call_count == 4
    mock_sleep.assert_called_with(300)
    assert mock_sleep.call_count == 4
    assert mock_rd.call_count == 5
    assert "Waited 300s, beam is no longer healthy. Waiting again." in caplog.text
    assert "Beam has not been healthy for 70 seconds" in caplog.text
