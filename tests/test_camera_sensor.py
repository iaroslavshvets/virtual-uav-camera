"""The camera's sensor: its blur is so many pixels of the frame, whatever the camera's height
and however the frame was drawn."""
from __future__ import annotations

import numpy as np

from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.pose import Pose
from virtual_uav_camera.synthetic_camera import ArrayReader, SyntheticPinholeCamera

WORLD_SIDE_PX = 2000
METRES_A_PIXEL = 1.0
BRIGHT, DARK = 250, 5
CLEARLY_NEITHER_GROUND = 30
FRAME_SIDE_PX = 200
FOV_DEG = 60.0
BLUR_PX = 3.0
LOW_AGL_M, HIGH_AGL_M = 80.0, 640.0
A_ROW_EITHER_WAY = 1
ROWS_A_SHARP_EDGE_SPANS = 3
ROWS_THE_BLUR_SPREADS_AN_EDGE_OVER_AT_LEAST = 5
ROLLED_OFF_LEVEL_DEG = 1.0


def _bright_ground_north_of_dark_ground() -> ArrayReader:
    world: UInt8Array = np.full((WORLD_SIDE_PX, WORLD_SIDE_PX, 3), DARK, np.uint8)
    world[: WORLD_SIDE_PX // 2] = BRIGHT
    return ArrayReader(world, METRES_A_PIXEL)


def _rows_between_the_two_grounds(agl_m: float, blur_px: float, roll_deg: float = 0.0) -> int:
    camera = SyntheticPinholeCamera(
        _bright_ground_north_of_dark_ground(), hfov_deg=FOV_DEG, out_px=FRAME_SIDE_PX,
        blur_px=blur_px, exposure_jitter=0.0, noise_std=0.0)
    brightness = camera.frame(Pose(0.0, 0.0, agl_m, roll_deg=roll_deg)).astype(float).mean(
        axis=(1, 2))
    return int(np.count_nonzero(
        (brightness > DARK + CLEARLY_NEITHER_GROUND)
        & (brightness < BRIGHT - CLEARLY_NEITHER_GROUND)))


def test_a_sensor_without_blur_leaves_an_edge_of_the_ground_sharp() -> None:
    assert _rows_between_the_two_grounds(HIGH_AGL_M, 0.0) <= ROWS_A_SHARP_EDGE_SPANS


def test_the_blur_is_as_many_pixels_of_the_frame_from_any_height() -> None:
    from_low = _rows_between_the_two_grounds(LOW_AGL_M, BLUR_PX)
    from_high = _rows_between_the_two_grounds(HIGH_AGL_M, BLUR_PX)

    assert from_high >= ROWS_THE_BLUR_SPREADS_AN_EDGE_OVER_AT_LEAST
    assert abs(from_low - from_high) <= A_ROW_EITHER_WAY


def test_the_blur_is_the_same_whether_the_frame_was_drawn_along_rays_or_not() -> None:
    level = _rows_between_the_two_grounds(HIGH_AGL_M, BLUR_PX)
    along_rays = _rows_between_the_two_grounds(HIGH_AGL_M, BLUR_PX, ROLLED_OFF_LEVEL_DEG)

    assert abs(level - along_rays) <= A_ROW_EITHER_WAY
