import json
from typing import Any
from unittest.mock import MagicMock, patch

import pytest
from bluesky import RunEngine

from crystallography_bluesky.i15_1.plans.generic_collection import (
    CentringScanType,
    DataCollectionScanType,
    GenericCollectionDevices,
    ScanType,
    setup_and_teardown_collection,
)


@pytest.mark.parametrize(
    "sample_metadata, scan_type",
    [
        ({"c": "d"}, DataCollectionScanType.DATA_COLLECTION),
        (None, CentringScanType.CENTRING),
    ],
)
def test_setup_and_tear_down_collection_changes_metadata_as_expected(
    sample_metadata: dict[str, Any] | None,
    scan_type: ScanType,
    run_engine: RunEngine,
    common_collection_devices: GenericCollectionDevices,
):
    air = {
        "pin": None,
        "kind": "Air",
        "filename": "i15-1-100645.nxs",
        "filepath": "/i15-1-100645.nxs",
        "tiled_id": "c47164c3-2e63-4cba-9cfd-ceec2cf459e2",
        "time_per_pdf": 10,
        "instrument_session": "cm44163-5",
        "list_of_temperatures": None,
        "instrument_session_directory": "/",
        "requires": [],
    }
    empty_capillary = {
        "pin": {"contents": None, "capillary": "bs1.0"},
        "kind": "Empty Capillary",
        "filename": "i15-1-100670.nxs",
        "filepath": "/i15-1-100670.nxs",
        "tiled_id": "fe22e966-6e06-4238-8ca3-9f478bb45de9",
        "time_per_pdf": 10,
        "instrument_session": "cm44163-5",
        "list_of_temperatures": None,
        "instrument_session_directory": "/",
        "requires": [air],
    }
    standard_sample = {
        "pin": {"contents": "Silicon", "capillary": "bs1.0"},
        "kind": "Standard Sample",
        "filename": "i15-1-100672.nxs",
        "filepath": "/i15-1-100672.nxs",
        "tiled_id": "b47f44e2-7012-434a-891f-87c3ae3f9c10",
        "time_per_pdf": 10,
        "instrument_session": "cm44163-5",
        "list_of_temperatures": None,
        "instrument_session_directory": "/",
        "requires": [air, empty_capillary],
    }
    with patch(
        "crystallography_bluesky.i15_1.plans.generic_collection.bpp.run_decorator"
    ) as mock_run_decorator:
        run_engine(
            setup_and_teardown_collection(
                frames=10,
                exposure_time=0.01,
                devices=common_collection_devices,
                collection=MagicMock(),
                scan_type=scan_type,
                metadata={
                    "experiment_definition": {"a": "b"},
                    "sample": sample_metadata,
                    "auxiliary_scans": {
                        "Air": air,
                        "Empty Capillary": empty_capillary,
                        "Standard Sample": standard_sample,
                    },
                },
            )
        )

    mock_run_decorator.assert_called_once_with(
        md={
            "experiment_definition": {"a": "b"},
            # sample changed to sample_info
            "sample_info": sample_metadata,
            "detectors": ["fastcs-eiger", "i0"],
            "scan_type": scan_type,
            "exposure_time_per_frame": 0.01,
            "geometry_calibration": json.dumps(
                {
                    "content": "Goniometer calibration v2",
                    "detector": "Eiger2 CdTe 500k",
                    "param": [0.25197546889062006],
                    "param_names": ["dist"],
                }
            ),
            # 'requires' field should be removed
            "auxiliary_scans": {
                "Air": {
                    "pin": None,
                    "kind": "Air",
                    "filename": "i15-1-100645.nxs",
                    "filepath": "/i15-1-100645.nxs",
                    "tiled_id": "c47164c3-2e63-4cba-9cfd-ceec2cf459e2",
                    "time_per_pdf": 10,
                    "instrument_session": "cm44163-5",
                    "list_of_temperatures": None,
                    "instrument_session_directory": "/",
                },
                "Empty Capillary": {
                    "pin": {"contents": None, "capillary": "bs1.0"},
                    "kind": "Empty Capillary",
                    "filename": "i15-1-100670.nxs",
                    "filepath": "/i15-1-100670.nxs",
                    "tiled_id": "fe22e966-6e06-4238-8ca3-9f478bb45de9",
                    "time_per_pdf": 10,
                    "instrument_session": "cm44163-5",
                    "list_of_temperatures": None,
                    "instrument_session_directory": "/",
                },
                "Standard Sample": {
                    "pin": {"contents": "Silicon", "capillary": "bs1.0"},
                    "kind": "Standard Sample",
                    "filename": "i15-1-100672.nxs",
                    "filepath": "/i15-1-100672.nxs",
                    "tiled_id": "b47f44e2-7012-434a-891f-87c3ae3f9c10",
                    "time_per_pdf": 10,
                    "instrument_session": "cm44163-5",
                    "list_of_temperatures": None,
                    "instrument_session_directory": "/",
                },
            },
        }
    )
