# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

Bluesky plans for Diamond Light Source crystallography beamlines (i11, i11-1, i15, i15-1). Plans are served to the beamlines by **blueapi**; devices come from **dodal** (installed from its `main` branch on GitHub) and are built on **ophyd-async**. Almost all active code is in i15-1.

## Commands

The project uses `uv` (dependencies are locked in `uv.lock`) and `tox` with `tox-uv`.

```bash
uv sync                                   # create/update the dev environment
pytest                                    # all tests (testpaths: docs src tests)
pytest tests/unit_tests/i15_1/test_centre_sample.py              # one file
pytest tests/unit_tests/i15_1/test_centre_sample.py::test_name   # one test
pytest tests/unit_tests/i15_1 -k "centre and bounds"             # by keyword
ruff check --fix . && ruff format .       # lint + format
pyright src tests                         # type checking (strict mode)
tox -p                                    # pre-commit, type-checking and tests, as CI does
```

A local `venv/` (gitignored) may point at a Python under `/dls_sw`, so it only works on DLS machines. Anywhere else, use `uv sync` / `uv run`.

Pytest settings in `pyproject.toml` that matter:
- **`filterwarnings = error`:** any new warning fails tests. Add a scoped ignore with a linked issue instead of suppressing it broadly.
- **`timeout = 5`:** each test has a 5-second limit, so plans that sleep or poll must be mocked or patched in tests.
- **`asyncio_mode = auto`:** async fixtures and tests need no decorator.

CI runs on Python 3.11 to 3.14. Pyright is `strict` for `src`, with some checks relaxed for `tests`.

## Architecture

### Layout and plan exposure
Each beamline is a package `src/crystallography_bluesky/<beamline>/` containing `plans/` (and for i15-1, `callbacks/`). Blueapi exposes **only the names in `plans/__init__.py` `__all__`**, so a new user-facing plan must be added there. Each beamline also has a `<beamline>_blueapi_config.yaml`, which the `crystallography-bluesky login` CLI command reads (selected by the `BEAMLINE` env var).

### Device injection
Plans take their devices as default arguments built with `dodal.common.inject("<device_name>")`. In production, blueapi resolves these by name from the dodal beamline module. `inject("")` is used where the parameter is a composite dataclass whose fields blueapi fills in, e.g. `GenericCollectionDevices`. In tests, always pass the devices explicitly.

### i15-1 collection stack
- **`plans/generic_collection.py`** is the core that other collection plans build on:
  - **`GenericCollectionDevices`:** a pydantic dataclass holding the Eiger, the i0 tetramm, the zebra, the robot, tth, the attenuators, the hexapod and so on.
  - **`setup_and_teardown_collection`:** stages and prepares the detectors, opens the run with metadata (scan type, geometry calibration fetched from the daq-config-server), reads baseline devices, then completes, collects and unstages.
  - **`generic_per_step_collection`:** software-triggers the detectors through `zebra.inputs.soft_in_1` once per frame, then runs a caller-supplied `per_step()` plan after each frame.
  - **Scan types:** `ScanType` (`DataCollectionScanType | CentringScanType | AuxiliaryScanType`) mirrors an enum in the daq-queuing-service.
- **Plans built on it:** `static_collection`, `blower_collection`, `single_temperature_collection` and `centre_sample` each supply a `per_step` and their own setup.
- **Analysis hand-off:** `callbacks/analysis_callback.py` `TriggerAnalysisCallback` subscribes to a run (via `bpp.subs_wrapper`). On a successful run stop it submits the NeXus path (`data_session_directory` / `scan_file` from the start document, which blueapi adds in production) to the heliotrapi analysis service. A plan can then block on `wait_on_and_retrieve_result()`, which raises `TimeoutError` after 30 s (a failed analysis also shows up as a timeout).
- **`centre_sample`** scans hexapod z, then moves to the analysed centre:
  - **Scan points:** it takes `step_size` (a positive distance; the direction comes from `start_z` → `end_z`). `_calculate_scan_positions` turns this into a list of absolute positions, which also sets the frame count. If the range isn't a whole number of steps, the scan stops at the last point before `end_z` and logs a warning. A step bigger than the range raises `ValueError`.
  - **Moves:** after each frame, `per_step` moves (`bps.mv`) to the next absolute position. It doesn't move after the last frame; the next move is to the centre.
  - **Fallback:** it moves to z=0 if the analysis times out, or if the centre isn't strictly between `start_z` and `end_z`.
  - **External callers:** blueapi exposes it, so renaming or removing parameters breaks callers outside this repo, such as the queuing service.
- **Other plans:** `robot.py` handles sample load/unload, including the safety moves before robot actions. `wait_for_beam.py` polls beam health.

### Testing patterns (`tests/unit_tests/<beamline>/`)
- **Devices:** fixtures in `tests/unit_tests/i15_1/conftest.py` create real ophyd-async devices with `init_devices(mock=True)`. `common_collection_devices` assembles a full `GenericCollectionDevices`. The config-server geometry calibration is patched by an autouse fixture.
- **Checking message order:** use `RunEngineSimulator().simulate_plan(...)` with `assert_message_and_return_remaining`. Positions don't change in the simulator, so `bps.rd` returns nothing useful. Absolute moves (`bps.mv`) can be checked against their target value. Relative moves (`bps.mvr`) can only be checked as step sizes; to check where they end up, use a real RunEngine.
- **Checking behaviour and results:** use the `blueapi_run_engine` fixture, a real `RunEngine(call_returns_result=True)` with the metadata blueapi would add. Check device writes with `get_mock_put(signal)`. Mock motors don't update their readback on a move. Use `callback_on_mock_put` + `set_mock_value` to make it follow the setpoint when a plan uses `bps.mvr`/`bps.rd`, or when a test checks positions recorded in events.
- **Isolating plans that use analysis:** patch `generic_per_step_collection` with a small `@bpp.run_decorator()` plan so the analysis callback still sees a start and stop. Patch `AnalysisClient` in `crystallography_bluesky.i15_1.callbacks.analysis_callback` rather than the callback itself.
- **Checking where data was taken:** in `test_centre_sample.py`, `_run_centre_sample_recording_hexapod_positions` swaps in a collection that just calls `per_step` once per frame. It makes the hexapod z readback follow its setpoint, and records `hexapod-z` from each event in the `hexapod` stream. Reuse this pattern for other per-step scans.
