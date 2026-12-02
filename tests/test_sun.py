"""Where the sun stands over a place at a moment."""
from __future__ import annotations

from datetime import UTC, datetime

import pytest

from virtual_uav_camera.sun import Sun

KYIV_REGION = (50.906, 30.632)
# What Sentinel-2's own record says of its picture of that ground taken at that moment.
SENTINEL_PICTURE_TAKEN = datetime(2026, 7, 18, 9, 16, 10, tzinfo=UTC)
SENTINEL_SUN_ELEVATION_DEG, SENTINEL_SUN_AZIMUTH_DEG = 58.66, 158.29
WITHIN_DEG = 0.3
TROPIC_OF_CANCER_DEG = 23.44


def test_the_sun_stands_where_a_satellite_s_record_puts_it() -> None:
    sun = Sun.over(*KYIV_REGION, SENTINEL_PICTURE_TAKEN)

    assert sun.elevation_deg == pytest.approx(SENTINEL_SUN_ELEVATION_DEG, abs=WITHIN_DEG)
    assert sun.azimuth_deg == pytest.approx(SENTINEL_SUN_AZIMUTH_DEG, abs=WITHIN_DEG)


def test_at_the_june_solstice_the_sun_is_overhead_on_the_tropic_at_noon() -> None:
    sun = Sun.over(TROPIC_OF_CANCER_DEG, 0.0, datetime(2026, 6, 21, 12, 2, tzinfo=UTC))

    assert sun.elevation_deg == pytest.approx(90.0, abs=0.5)


def test_in_the_north_the_noon_sun_is_due_south_and_the_afternoon_sun_west_of_it() -> None:
    noon = Sun.over(50.0, 0.0, datetime(2026, 3, 20, 12, 7, tzinfo=UTC))
    afternoon = Sun.over(50.0, 0.0, datetime(2026, 3, 20, 15, 7, tzinfo=UTC))

    assert noon.azimuth_deg == pytest.approx(180.0, abs=1.0)
    assert noon.elevation_deg == pytest.approx(40.0, abs=0.5)
    assert 180.0 < afternoon.azimuth_deg < 270.0
    assert afternoon.elevation_deg < noon.elevation_deg


def test_at_night_the_sun_is_below_the_horizon() -> None:
    assert Sun.over(*KYIV_REGION, datetime(2026, 7, 18, 22, 0, tzinfo=UTC)).elevation_deg < -10.0


def test_a_moment_without_its_time_zone_is_refused() -> None:
    with pytest.raises(ValueError, match="time zone"):
        Sun.over(*KYIV_REGION, datetime(2026, 7, 18, 9, 16, 10))
