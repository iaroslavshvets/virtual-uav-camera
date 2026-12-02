"""Time of day: the light the sun's elevation leaves on the ground, how a camera exposes for
it, and what both do to a frame. No shadow is drawn."""
from __future__ import annotations

import cv2
import numpy as np
import pytest

from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.daylight import (
    BRIGHTEST_SUNLIGHT_LUX,
    CIVIL_DUSK_LUX,
    SUNSET_LUX,
    brightening_for,
    daylight,
    luminance_of,
)
from virtual_uav_camera.pose import Pose
from virtual_uav_camera.synthetic_camera import ArrayReader, SyntheticPinholeCamera

OVERHEAD_DEG = 90.0
SUNSET_DEG = 0.0
CIVIL_DUSK_DEG = -6.0
NIGHT_DEG = -18.0
WORLD_SIDE_PX = 1200
CAMERA_AGL_M = 90.0


def _red_over_blue(light: tuple[float, float, float]) -> float:
    return light[0] / light[2]


def test_under_the_sun_overhead_the_light_is_what_the_imagery_has() -> None:
    assert daylight(OVERHEAD_DEG) == pytest.approx((1.0, 1.0, 1.0))
    assert brightening_for(daylight(OVERHEAD_DEG)) == pytest.approx(1.0)


def test_the_light_dims_as_the_sun_sinks() -> None:
    by_elevation = [luminance_of(daylight(elevation_deg))
                    for elevation_deg in (90.0, 60.0, 30.0, 10.0, 2.0, 0.0, -3.0, -6.0, -12.0)]

    assert by_elevation == sorted(by_elevation, reverse=True)
    assert by_elevation[1] > 0.75, "a summer midday is most of the light there can be"


def test_sunset_and_civil_dusk_are_as_dark_as_they_are_measured() -> None:
    assert luminance_of(daylight(SUNSET_DEG)) == pytest.approx(
        SUNSET_LUX / BRIGHTEST_SUNLIGHT_LUX, rel=0.02)
    assert luminance_of(daylight(CIVIL_DUSK_DEG)) == pytest.approx(
        CIVIL_DUSK_LUX / BRIGHTEST_SUNLIGHT_LUX, rel=0.02)


def test_a_low_sun_s_light_is_warmer_and_twilight_is_the_sky_s_blue() -> None:
    assert _red_over_blue(daylight(5.0)) > _red_over_blue(daylight(60.0)) > 0.99
    assert _red_over_blue(daylight(-4.0)) < 0.7


def test_a_camera_exposes_for_the_light_as_far_as_it_can() -> None:
    for elevation_deg in (60.0, 10.0, SUNSET_DEG):
        light = daylight(elevation_deg)
        assert luminance_of(light) * brightening_for(light) == pytest.approx(1.0)
    dusk, night = daylight(CIVIL_DUSK_DEG), daylight(NIGHT_DEG)
    assert brightening_for(dusk) == brightening_for(night)
    assert luminance_of(dusk) * brightening_for(dusk) < 0.1


def _world() -> ArrayReader:
    rng = np.random.default_rng(4)
    coarse = rng.random((60, 60)).astype(np.float32)
    smooth = np.asarray(cv2.resize(coarse, (WORLD_SIDE_PX, WORLD_SIDE_PX),
                                   interpolation=cv2.INTER_CUBIC), dtype=np.float32)
    grey = (60 + 120 * (smooth - smooth.min()) / (np.ptp(smooth) + 1e-9)).astype(np.uint8)
    picture: UInt8Array = np.stack([grey, grey, grey], axis=-1)
    return ArrayReader(picture, 0.5, origin_lat=50.75, origin_lon=30.2)


def _frame(sun_elevation_deg: float | None) -> UInt8Array:
    camera = SyntheticPinholeCamera(
        _world(), hfov_deg=60.0, out_px=160, blur_px=0.0, exposure_jitter=0.0, noise_std=0.0)
    return camera.frame(
        Pose(50.75, 30.2, CAMERA_AGL_M),
        {} if sun_elevation_deg is None else {"sun_elevation_deg": sun_elevation_deg})


def _colour(frame: UInt8Array) -> tuple[float, float, float]:
    red, green, blue = (float(level) for level in frame.reshape(-1, 3).mean(axis=0))
    return red, green, blue


def test_a_frame_drawn_with_no_time_of_day_has_the_imagery_s_own_light() -> None:
    assert np.array_equal(_frame(OVERHEAD_DEG), _frame(None))


def test_by_day_a_frame_is_as_bright_whatever_the_hour_and_warmer_under_a_low_sun() -> None:
    midday, evening = _colour(_frame(60.0)), _colour(_frame(5.0))

    assert evening[1] == pytest.approx(midday[1], rel=0.03)
    assert evening[0] / evening[2] > midday[0] / midday[2]


def test_at_dusk_a_frame_is_dark_and_blue_and_at_night_black() -> None:
    midday, dusk, night = (_colour(_frame(elevation_deg))
                           for elevation_deg in (60.0, CIVIL_DUSK_DEG, NIGHT_DEG))

    assert dusk[1] < 0.5 * midday[1]
    assert dusk[2] > 1.2 * dusk[0]
    assert max(night) < 2.0
