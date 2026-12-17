from crystallography_bluesky.i11.plans.mythen_scans import create_steps


def test_create_steps():
    assert create_steps(1, 2, 0.5) == [1.0, 1.5, 2.0]
