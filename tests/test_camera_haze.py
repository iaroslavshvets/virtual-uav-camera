"""Haze from the air: each pixel's ground is seen through the air between it and the camera,
so haze grows with the distance, and it glows toward the sun."""
from __future__ import annotations

import math

import cv2
import numpy as np
import pytest

from virtual_uav_camera.arrays import FloatArray, UInt8Array
from virtual_uav_camera.conditions import FrameConditions
from virtual_uav_camera.ground_view import GroundView, RaysOfAView
from virtual_uav_camera.pose import Pose
from virtual_uav_camera.scene_light import HORIZON_HAZE_COLOUR, SceneLight
from virtual_uav_camera.synthetic_camera import ArrayReader, SyntheticPinholeCamera

SIDE_PX = 2
AGL_M = 500.0
VISIBILITY_KM = 10.0
# Meteorological visibility: the distance over which the air leaves a fiftieth of contrast.
CONTRAST_LEFT_AT_THE_VISIBILITY = 1.0 / 50.0
GROUND_COLOUR = (40.0, 90.0, 50.0)
HAZE = np.array(HORIZON_HAZE_COLOUR)
WITHIN_LEVELS = 0.01
SUN_LOW_IN_THE_SOUTH: FrameConditions = {"sun_elevation_deg": 20.0, "sun_azimuth_deg": 180.0}
WORLD_SIDE_PX = 2400


def _rays(*below_the_horizon_deg_and_bearing_deg: tuple[float, float]) -> RaysOfAView:
    """Four rays, each this far below the horizon on this bearing, of no particular length."""
    north, east, down = (np.empty((SIDE_PX, SIDE_PX)) for _ in range(3))
    for pixel, (below_deg, bearing_deg) in enumerate(below_the_horizon_deg_and_bearing_deg):
        length = 1.0 + pixel
        level = length * math.cos(math.radians(below_deg))
        north.flat[pixel] = level * math.cos(math.radians(bearing_deg))
        east.flat[pixel] = level * math.sin(math.radians(bearing_deg))
        down.flat[pixel] = length * math.sin(math.radians(below_deg))
    return RaysOfAView(north, east, down)


STRAIGHT_DOWN, STEEP_NORTH, SHALLOW_NORTH, SHALLOW_SOUTH = (
    (90.0, 0.0), (30.0, 0.0), (10.0, 0.0), (10.0, 180.0))


def _seen(conditions: FrameConditions,
          colour: tuple[float, float, float] = GROUND_COLOUR) -> FloatArray:
    imagery: UInt8Array = np.empty((SIDE_PX, SIDE_PX, 3), np.uint8)
    imagery[:] = colour
    view = GroundView(imagery, rays=_rays(
        STRAIGHT_DOWN, STEEP_NORTH, SHALLOW_NORTH, SHALLOW_SOUTH))
    stage = SceneLight(SIDE_PX, SIDE_PX, SIDE_PX, np.random.default_rng(0))
    return np.asarray(stage.through_the_air(view, AGL_M, conditions), np.float64).reshape(-1, 3)


def _through(slant_m: float, colour: tuple[float, float, float] = GROUND_COLOUR) -> FloatArray:
    left = CONTRAST_LEFT_AT_THE_VISIBILITY ** (slant_m / (VISIBILITY_KM * 1000.0))
    return np.array(colour) * left + HAZE * (1.0 - left)


def test_ground_is_seen_through_the_air_between_it_and_the_camera() -> None:
    straight_down, steep, shallow, _ = _seen({"visibility_km": VISIBILITY_KM})

    assert straight_down == pytest.approx(_through(AGL_M), abs=WITHIN_LEVELS)
    assert steep == pytest.approx(
        _through(AGL_M / math.sin(math.radians(30.0))), abs=WITHIN_LEVELS)
    assert shallow == pytest.approx(
        _through(AGL_M / math.sin(math.radians(10.0))), abs=WITHIN_LEVELS)


def test_in_air_no_visibility_is_given_for_the_near_ground_is_as_the_imagery_has_it() -> None:
    assert _seen({}) == pytest.approx(np.tile(GROUND_COLOUR, (SIDE_PX * SIDE_PX, 1)))


def test_with_no_sun_placed_haze_is_as_bright_whichever_way_the_camera_looks() -> None:
    _, _, north, south = _seen({"visibility_km": VISIBILITY_KM})

    assert north == pytest.approx(south)


def test_haze_glows_toward_the_sun_and_is_dull_looking_away_from_it() -> None:
    _, _, north, south = _seen(
        {"visibility_km": VISIBILITY_KM, **SUN_LOW_IN_THE_SOUTH}, colour=(0.0, 0.0, 0.0))

    assert south.sum() > 3.0 * north.sum() > 0.0


def test_the_sun_overhead_lights_the_haze_under_a_camera_evenly_all_round() -> None:
    _, _, north, south = _seen(
        {"visibility_km": VISIBILITY_KM, "sun_elevation_deg": 90.0, "sun_azimuth_deg": 0.0})

    assert north == pytest.approx(south)


def test_rays_tell_how_far_below_the_horizon_and_how_near_the_sun_they_look() -> None:
    rays = _rays(STRAIGHT_DOWN, STEEP_NORTH, SHALLOW_NORTH, SHALLOW_SOUTH)

    assert rays.sines_below_the_horizon().ravel() == pytest.approx(
        [1.0, 0.5, math.sin(math.radians(10.0)), math.sin(math.radians(10.0))])
    toward_a_sun_due_south_20_up = rays.cosines_of_the_angle_from_the_sun(20.0, 180.0).ravel()
    assert toward_a_sun_due_south_20_up[3] == pytest.approx(math.cos(math.radians(30.0)))
    assert toward_a_sun_due_south_20_up[2] == pytest.approx(math.cos(math.radians(170.0)))
    assert toward_a_sun_due_south_20_up[0] == pytest.approx(math.cos(math.radians(110.0)))


def _world() -> ArrayReader:
    rng = np.random.default_rng(11)
    coarse = rng.random((120, 120)).astype(np.float32)
    smooth = np.asarray(cv2.resize(coarse, (WORLD_SIDE_PX, WORLD_SIDE_PX),
                                   interpolation=cv2.INTER_CUBIC), dtype=np.float32)
    grey = (40 + 180 * (smooth - smooth.min()) / (np.ptp(smooth) + 1e-9)).astype(np.uint8)
    picture: UInt8Array = np.stack([grey, grey, grey], axis=-1)
    return ArrayReader(picture, 0.5, origin_lat=50.75, origin_lon=30.2)


def _camera(tilt_below_the_horizon_deg: float) -> SyntheticPinholeCamera:
    return SyntheticPinholeCamera(
        _world(), hfov_deg=50.0, out_px=160, blur_px=0.0, exposure_jitter=0.0, noise_std=0.0,
        tilt_down_from_horizontal_deg=tilt_below_the_horizon_deg)


def _contrast_left(hazed: UInt8Array, clear: UInt8Array) -> float:
    return float(hazed.astype(np.float64).std() / clear.astype(np.float64).std())


def test_a_camera_looking_straight_down_from_level_flight_sees_haze_over_its_height() -> None:
    pose = Pose(50.75, 30.2, 90.0)
    clear = _camera(90.0).frame(pose)
    hazed = _camera(90.0).frame(pose, {"visibility_km": 0.5})

    assert _contrast_left(hazed, clear) == pytest.approx(
        CONTRAST_LEFT_AT_THE_VISIBILITY ** (90.0 / 500.0), abs=0.06)


def test_the_far_side_of_a_slanted_picture_is_hazier_than_its_near_side() -> None:
    pose = Pose(50.75, 30.2, 60.0)
    clear = _camera(50.0).frame(pose)
    hazed = _camera(50.0).frame(pose, {"visibility_km": 0.5})
    far, near = slice(0, 40), slice(120, 160)

    assert _contrast_left(hazed[far], clear[far]) < 0.8 * _contrast_left(hazed[near], clear[near])
