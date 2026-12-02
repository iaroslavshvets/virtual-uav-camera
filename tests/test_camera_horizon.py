"""Past the ground the imagery is drawn for, the synthetic camera shows what a camera would:
ground too far to draw fading into the haze toward the horizon, and sky above it."""
from __future__ import annotations

import math

import cv2
import numpy as np
import pytest

from virtual_uav_camera.arrays import BoolArray, FloatArray, UInt8Array
from virtual_uav_camera.ground_view import (
    GROUND_DRAWN_OUT_TO_AGL,
    IMAGERY_FADES_FROM_AGL,
    BeyondTheDrawnGround,
    GroundView,
)
from virtual_uav_camera.pose import Pose
from virtual_uav_camera.scene_light import (
    CONTRAST_LEFT_AT_THE_VISIBILITY_LOG,
    HORIZON_HAZE_COLOUR,
    SKY_IS_ZENITH_BLUE_FROM_DEG,
    ZENITH_SKY_COLOUR,
    SceneLight,
)
from virtual_uav_camera.synthetic_camera import ArrayReader, SyntheticPinholeCamera

LATITUDE_DEG, LONGITUDE_DEG = 50.75, 30.2
WORLD_SIDE_PX = 2400
WORLD_METRES_PER_PIXEL = 0.5
TEXTURE_CELLS = 120
# Low enough that all the ground the imagery is drawn for lies inside the world.
CAMERA_AGL_M = 90.0
CAMERA_FOV_DEG = 60.0
CAMERA_SIDE_PX = 320
# A camera looking this little below the horizon sees it, and sky above it.
SHALLOW_TILT_BELOW_THE_HORIZON_DEG = 25.0
STEEP_BANK_DEG = 60.0
WIDE_FOV_DEG = 96.0
HAZY_VISIBILITY_KM = 5.0
ROWS_OF_SKY = slice(0, 26)
ROW_JUST_BELOW_THE_HORIZON = 33
ROW_JUST_PAST_THE_DRAWN_GROUND = 80
# A smooth fill has no texture: a row of it is one colour to within this.
SMOOTH_WITHIN_LEVELS = 2.0
# The stage works in single precision.
COLOUR_TOLERANCE_LEVELS = 1e-3
STAGE_PICTURE_SIDE_PX = 4
IMAGERY_COLOUR = (40.0, 90.0, 50.0)
FAR_GROUND_COLOUR = (80.0, 100.0, 70.0)
# So low that the air between the camera and the ground under it adds no haze of its own, and
# a ray this little below the horizon still meets the ground kilometres away.
STAGE_AGL_M = 1.0
STAGE_VISIBILITY_KM = 20.0
SINE_BELOW_THE_HORIZON_OF_FAR_GROUND = 1e-4


def _textured_world() -> ArrayReader:
    rng = np.random.default_rng(9)
    coarse = rng.random((TEXTURE_CELLS, TEXTURE_CELLS)).astype(np.float32)
    smooth = np.asarray(cv2.resize(coarse, (WORLD_SIDE_PX, WORLD_SIDE_PX),
                                   interpolation=cv2.INTER_CUBIC), dtype=np.float32)
    grey = (40 + 180 * (smooth - smooth.min()) / (np.ptp(smooth) + 1e-9)).astype(np.uint8)
    world: UInt8Array = np.stack([grey, np.roll(grey, 17, axis=0), np.roll(grey, 31, axis=1)],
                                 axis=-1)
    return ArrayReader(world, WORLD_METRES_PER_PIXEL, origin_lat=LATITUDE_DEG,
                       origin_lon=LONGITUDE_DEG)


def _camera(*, tilt_below_the_horizon_deg: float = 90.0,
            fov_deg: float = CAMERA_FOV_DEG) -> SyntheticPinholeCamera:
    return SyntheticPinholeCamera(
        _textured_world(), hfov_deg=fov_deg, out_px=CAMERA_SIDE_PX, blur_px=0.0,
        exposure_jitter=0.0, noise_std=0.0,
        tilt_down_from_horizontal_deg=tilt_below_the_horizon_deg)


def _level_flight_north(bank_deg: float = 0.0) -> Pose:
    return Pose(LATITUDE_DEG, LONGITUDE_DEG, CAMERA_AGL_M, 0.0, bank_deg, 0.0)


def _blue_over_red(rows: UInt8Array) -> float:
    return float(rows[..., 2].mean()) - float(rows[..., 0].mean())


def _apart(colour: FloatArray, other: tuple[float, float, float]) -> float:
    return float(np.linalg.norm(colour - np.array(other)))


def test_a_camera_that_sees_above_the_horizon_shows_sky_bluer_the_higher_it_looks() -> None:
    frame = _camera(tilt_below_the_horizon_deg=SHALLOW_TILT_BELOW_THE_HORIZON_DEG).frame(
        _level_flight_north())

    sky = frame[ROWS_OF_SKY]
    assert int(sky.max(axis=2).min()) > 0, "no pixel of the sky is black"
    assert _blue_over_red(sky) > 0
    assert _blue_over_red(frame[ROWS_OF_SKY.start]) > _blue_over_red(frame[ROWS_OF_SKY.stop - 1])


def test_ground_too_far_to_draw_fades_into_the_haze_toward_the_horizon() -> None:
    frame = _camera(tilt_below_the_horizon_deg=SHALLOW_TILT_BELOW_THE_HORIZON_DEG).frame(
        _level_flight_north(), {"visibility_km": HAZY_VISIBILITY_KM})

    at_the_horizon: FloatArray = frame[ROW_JUST_BELOW_THE_HORIZON].astype(np.float64)
    past_the_drawn_ground: FloatArray = frame[ROW_JUST_PAST_THE_DRAWN_GROUND].astype(np.float64)
    assert float(past_the_drawn_ground.std(axis=0).max()) < SMOOTH_WITHIN_LEVELS
    assert int(frame[ROW_JUST_PAST_THE_DRAWN_GROUND].max(axis=1).min()) > 0
    assert (_apart(at_the_horizon.mean(axis=0), HORIZON_HAZE_COLOUR)
            < _apart(past_the_drawn_ground.mean(axis=0), HORIZON_HAZE_COLOUR))


def test_a_steeply_banked_camera_has_no_black_in_its_picture() -> None:
    frame = _camera(fov_deg=WIDE_FOV_DEG).frame(_level_flight_north(bank_deg=STEEP_BANK_DEG))

    assert int(frame.max(axis=2).min()) > 0


def _stage() -> SceneLight:
    return SceneLight(STAGE_PICTURE_SIDE_PX, STAGE_PICTURE_SIDE_PX, STAGE_PICTURE_SIDE_PX,
                      np.random.default_rng(0))


def _imagery() -> UInt8Array:
    picture: UInt8Array = np.empty((STAGE_PICTURE_SIDE_PX, STAGE_PICTURE_SIDE_PX, 3), np.uint8)
    picture[:] = IMAGERY_COLOUR
    return picture


def _view_whose_first_pixel(*, drawn: bool, range_in_agl: float,
                            sine_below_the_horizon: float) -> GroundView:
    """A picture of plain imagery, near ground everywhere but for its first pixel."""
    shape = (STAGE_PICTURE_SIDE_PX, STAGE_PICTURE_SIDE_PX)
    drawn_pixels: BoolArray = np.ones(shape, np.bool_)
    ranges: FloatArray = np.ones(shape, np.float64)
    sines: FloatArray = np.full(shape, math.sin(math.atan(1.0)), np.float64)
    drawn_pixels[0, 0], ranges[0, 0], sines[0, 0] = drawn, range_in_agl, sine_below_the_horizon
    return GroundView(_imagery(), BeyondTheDrawnGround(
        drawn_pixels, ranges, sines, FAR_GROUND_COLOUR))


def _seen(view: GroundView) -> FloatArray:
    return np.asarray(_stage().through_the_air(
        view, STAGE_AGL_M, {"visibility_km": STAGE_VISIBILITY_KM}), np.float64)


def _hazed(colour: tuple[float, float, float], slant_m: float) -> FloatArray:
    seen_through = math.exp(
        -CONTRAST_LEFT_AT_THE_VISIBILITY_LOG * slant_m / (STAGE_VISIBILITY_KM * 1000.0))
    return (np.array(colour) * seen_through
            + np.array(HORIZON_HAZE_COLOUR) * (1.0 - seen_through))


def test_ground_past_the_drawn_ground_is_the_far_ground_s_colour_through_its_distance_of_air(
        ) -> None:
    seen = _seen(_view_whose_first_pixel(
        drawn=False, range_in_agl=math.inf,
        sine_below_the_horizon=SINE_BELOW_THE_HORIZON_OF_FAR_GROUND))

    far_ground = _hazed(FAR_GROUND_COLOUR, STAGE_AGL_M / SINE_BELOW_THE_HORIZON_OF_FAR_GROUND)
    assert seen[0, 0] == pytest.approx(far_ground, abs=COLOUR_TOLERANCE_LEVELS)
    assert _apart(far_ground, FAR_GROUND_COLOUR) > _apart(far_ground, HORIZON_HAZE_COLOUR), (
        "this far away the far ground is more haze than ground")


@pytest.mark.parametrize(("above_the_horizon_deg", "sky"), [
    (0.0, HORIZON_HAZE_COLOUR),
    (SKY_IS_ZENITH_BLUE_FROM_DEG, ZENITH_SKY_COLOUR),
    (80.0, ZENITH_SKY_COLOUR),
])
def test_the_sky_runs_from_the_haze_at_the_horizon_to_blue_overhead(
        above_the_horizon_deg: float, sky: tuple[float, float, float]) -> None:
    seen = _seen(_view_whose_first_pixel(
        drawn=False, range_in_agl=math.inf,
        sine_below_the_horizon=-math.sin(math.radians(above_the_horizon_deg))))

    assert seen[0, 0] == pytest.approx(np.array(sky), abs=COLOUR_TOLERANCE_LEVELS)


def test_drawn_ground_gives_way_to_the_far_ground_evenly_over_its_last_stretch() -> None:
    half_way = (IMAGERY_FADES_FROM_AGL + GROUND_DRAWN_OUT_TO_AGL) / 2.0
    sine_below = math.sin(math.atan(1.0 / half_way))
    seen = _seen(_view_whose_first_pixel(
        drawn=True, range_in_agl=half_way, sine_below_the_horizon=sine_below))

    half_and_half = (IMAGERY_COLOUR[0] + FAR_GROUND_COLOUR[0]) / 2.0, (
        IMAGERY_COLOUR[1] + FAR_GROUND_COLOUR[1]) / 2.0, (
        IMAGERY_COLOUR[2] + FAR_GROUND_COLOUR[2]) / 2.0
    assert seen[0, 0] == pytest.approx(
        _hazed(half_and_half, STAGE_AGL_M / sine_below), abs=COLOUR_TOLERANCE_LEVELS)


def test_ground_nearer_than_its_last_stretch_is_the_imagery_through_its_distance_of_air(
        ) -> None:
    seen = _seen(_view_whose_first_pixel(
        drawn=False, range_in_agl=math.inf,
        sine_below_the_horizon=SINE_BELOW_THE_HORIZON_OF_FAR_GROUND))

    slant_of_the_near_ground_m = STAGE_AGL_M / math.sin(math.atan(1.0))
    assert seen[1, 1] == pytest.approx(
        _hazed(IMAGERY_COLOUR, slant_of_the_near_ground_m), abs=COLOUR_TOLERANCE_LEVELS)
    assert seen[1, 1] == pytest.approx(np.array(IMAGERY_COLOUR), abs=0.1), (
        "so near, the air adds next to nothing")


def test_a_view_of_near_ground_alone_reaches_the_sensor_as_it_was_drawn() -> None:
    imagery = _imagery()

    seen = _stage().through_the_air(GroundView(imagery), 1.0, {})

    assert seen is imagery
