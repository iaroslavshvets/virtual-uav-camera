"""The synthetic camera over terrain: ground that stands higher or lower than the ground under
the aircraft is seen where its height puts it, and level ground is seen as before."""
from __future__ import annotations

import math

import cv2
import numpy as np

from virtual_uav_camera.arrays import FloatArray, UInt8Array
from virtual_uav_camera.places import METRES_PER_DEGREE
from virtual_uav_camera.pose import Pose
from virtual_uav_camera.synthetic_camera import ArrayReader, SyntheticPinholeCamera, Terrain

LATITUDE_DEG, LONGITUDE_DEG = 50.75, 30.2
WORLD_SIDE_PX = 2400
WORLD_METRES_PER_PIXEL = 0.5
GROUND_BRIGHTNESS = 30
MARKER_BRIGHTNESS = 255
MARKER_SEEN_ABOVE = 128
MARKER_EAST_M = 150.0
MARKER_SIDE_M = 8.0
CAMERA_FOV_DEG = 60.0
CAMERA_SIDE_PX = 512
CAMERA_AGL_M = 300.0
GROUND_UNDER_THE_AIRCRAFT_MSL_M = 120.0
PLATEAU_HEIGHT_M = 30.0
# The ground keeps the aircraft's own level this far east, then rises evenly to the plateau.
RISE_STARTS_EAST_M = 40.0
RISE_ENDS_EAST_M = 100.0
MARKER_PLACE_TOLERANCE_PX = 1.5
BANK_DEG = 18.0
PITCH_DEG = -4.0
HEADING_DEG = 35.0
TEXTURE_CELLS = 120
STEP_EAST_M = 6.0
BANKS_FLOWN_DEG = (-25.0, -10.0, 0.0, 10.0, 25.0)
# Ground that rolls over a distance near the spacing its elevations are kept at: what the
# picture shows of it depends on where exactly the kept elevations stand.
ROLL_HEIGHT_M = 20.0
ROLL_LENGTH_M = 37.0
ANOTHER_WINDOW_S_CENTRE_EAST_M = 333.0
# The same ground cut from a window with another corner samples the mosaic at coordinates
# rounded differently to single precision: a pixel here and there comes out a level apart.
INTERPOLATION_ROUNDING_LEVELS = 1


class _RampToAPlateau:
    """Terrain level with the ground under the origin, rising to the east to a plateau
    ``height_m`` above it (below it, when negative). It counts how often it is asked."""

    def __init__(self, height_m: float) -> None:
        self._height_m = height_m
        self.asked = 0

    def elevations_m_at(self, latitudes_deg: FloatArray, longitudes_deg: FloatArray) -> FloatArray:
        self.asked += 1
        east_m = ((longitudes_deg - LONGITUDE_DEG) * METRES_PER_DEGREE
                  * math.cos(math.radians(LATITUDE_DEG)))
        risen = np.clip(
            (east_m - RISE_STARTS_EAST_M) / (RISE_ENDS_EAST_M - RISE_STARTS_EAST_M), 0.0, 1.0)
        return GROUND_UNDER_THE_AIRCRAFT_MSL_M + self._height_m * risen


class _RollingGround:
    def elevations_m_at(self, latitudes_deg: FloatArray, longitudes_deg: FloatArray) -> FloatArray:
        east_m = ((longitudes_deg - LONGITUDE_DEG) * METRES_PER_DEGREE
                  * math.cos(math.radians(LATITUDE_DEG)))
        north_m = (latitudes_deg - LATITUDE_DEG) * METRES_PER_DEGREE
        return GROUND_UNDER_THE_AIRCRAFT_MSL_M + ROLL_HEIGHT_M * (
            np.sin(2.0 * math.pi * east_m / ROLL_LENGTH_M)
            * np.cos(2.0 * math.pi * north_m / ROLL_LENGTH_M))


class _NoTerrainKnown:
    def elevations_m_at(self, latitudes_deg: FloatArray, longitudes_deg: FloatArray) -> FloatArray:
        return np.full(np.broadcast_shapes(latitudes_deg.shape, longitudes_deg.shape), math.nan)


def _world_with_a_marker_to_the_east() -> ArrayReader:
    world: UInt8Array = np.full((WORLD_SIDE_PX, WORLD_SIDE_PX, 3), GROUND_BRIGHTNESS, np.uint8)
    centre = WORLD_SIDE_PX // 2
    half_px = round(MARKER_SIDE_M / WORLD_METRES_PER_PIXEL / 2)
    east_px = centre + round(MARKER_EAST_M / WORLD_METRES_PER_PIXEL)
    world[centre - half_px:centre + half_px, east_px - half_px:east_px + half_px] = (
        MARKER_BRIGHTNESS)
    return ArrayReader(world, WORLD_METRES_PER_PIXEL, origin_lat=LATITUDE_DEG,
                       origin_lon=LONGITUDE_DEG)


def _textured_world() -> ArrayReader:
    rng = np.random.default_rng(3)
    coarse = rng.random((TEXTURE_CELLS, TEXTURE_CELLS)).astype(np.float32)
    smooth = np.asarray(cv2.resize(coarse, (WORLD_SIDE_PX, WORLD_SIDE_PX),
                                   interpolation=cv2.INTER_CUBIC), dtype=np.float32)
    grey = (40 + 180 * (smooth - smooth.min()) / (np.ptp(smooth) + 1e-9)).astype(np.uint8)
    world: UInt8Array = np.stack([grey, np.roll(grey, 17, axis=0), np.roll(grey, 31, axis=1)],
                                 axis=-1)
    return ArrayReader(world, WORLD_METRES_PER_PIXEL, origin_lat=LATITUDE_DEG,
                       origin_lon=LONGITUDE_DEG)


def _camera(world: ArrayReader, terrain: Terrain | None) -> SyntheticPinholeCamera:
    return SyntheticPinholeCamera(
        world, hfov_deg=CAMERA_FOV_DEG, out_px=CAMERA_SIDE_PX, blur_px=0.0, exposure_jitter=0.0,
        noise_std=0.0, terrain=terrain)


def _over_the_origin(*, east_m: float = 0.0, heading_deg: float = 0.0, bank_deg: float = 0.0,
                     pitch_deg: float = 0.0) -> Pose:
    return Pose(
        LATITUDE_DEG,
        LONGITUDE_DEG + east_m / (
            METRES_PER_DEGREE * math.cos(math.radians(LATITUDE_DEG))),
        CAMERA_AGL_M, heading_deg, bank_deg, pitch_deg)


def _marker_place_px(frame: UInt8Array) -> tuple[float, float]:
    """The marker's centre, right of and below the picture's own centre."""
    rows, columns = np.nonzero(frame[:, :, 0] > MARKER_SEEN_ABOVE)
    assert rows.size > 0, "the marker is not in the picture"
    centre = (CAMERA_SIDE_PX - 1) / 2.0
    return float(columns.mean()) - centre, float(rows.mean()) - centre


def _marker_seen_right_of_centre_px(height_above_the_marker_m: float) -> float:
    focal_px = (CAMERA_SIDE_PX / 2.0) / math.tan(math.radians(CAMERA_FOV_DEG / 2.0))
    return MARKER_EAST_M / height_above_the_marker_m * focal_px


def test_ground_that_stands_higher_is_seen_farther_from_the_picture_s_centre() -> None:
    world = _world_with_a_marker_to_the_east()

    right_px, below_px = _marker_place_px(
        _camera(world, _RampToAPlateau(PLATEAU_HEIGHT_M)).frame(_over_the_origin()))

    assert abs(right_px - _marker_seen_right_of_centre_px(CAMERA_AGL_M - PLATEAU_HEIGHT_M)) < (
        MARKER_PLACE_TOLERANCE_PX)
    assert abs(below_px) < MARKER_PLACE_TOLERANCE_PX
    assert right_px > _marker_seen_right_of_centre_px(CAMERA_AGL_M) + 10 * MARKER_PLACE_TOLERANCE_PX


def test_ground_that_lies_lower_is_seen_nearer_the_picture_s_centre() -> None:
    world = _world_with_a_marker_to_the_east()

    right_px, below_px = _marker_place_px(
        _camera(world, _RampToAPlateau(-PLATEAU_HEIGHT_M)).frame(_over_the_origin()))

    assert abs(right_px - _marker_seen_right_of_centre_px(CAMERA_AGL_M + PLATEAU_HEIGHT_M)) < (
        MARKER_PLACE_TOLERANCE_PX)
    assert abs(below_px) < MARKER_PLACE_TOLERANCE_PX


def test_level_ground_is_seen_where_a_world_without_terrain_shows_it() -> None:
    world = _world_with_a_marker_to_the_east()

    right_px, below_px = _marker_place_px(
        _camera(world, _RampToAPlateau(0.0)).frame(_over_the_origin()))

    assert abs(right_px - _marker_seen_right_of_centre_px(CAMERA_AGL_M)) < MARKER_PLACE_TOLERANCE_PX
    assert abs(below_px) < MARKER_PLACE_TOLERANCE_PX


def test_a_banked_camera_over_level_terrain_draws_the_very_frame_it_draws_without_terrain() -> None:
    world = _textured_world()
    pose = _over_the_origin(heading_deg=HEADING_DEG, bank_deg=BANK_DEG, pitch_deg=PITCH_DEG)

    over_level_terrain = _camera(world, _RampToAPlateau(0.0)).frame(pose)

    assert np.array_equal(over_level_terrain, _camera(world, None).frame(pose))


def test_where_no_terrain_is_known_the_ground_is_level_with_the_ground_under_the_aircraft() -> None:
    world = _textured_world()
    pose = _over_the_origin(heading_deg=HEADING_DEG, bank_deg=BANK_DEG, pitch_deg=PITCH_DEG)

    assert np.array_equal(
        _camera(world, _NoTerrainKnown()).frame(pose), _camera(world, None).frame(pose))


def test_relief_turns_a_banked_picture_into_another_one() -> None:
    world = _textured_world()
    pose = _over_the_origin(heading_deg=HEADING_DEG, bank_deg=BANK_DEG, pitch_deg=PITCH_DEG)

    over_the_plateau = _camera(world, _RampToAPlateau(PLATEAU_HEIGHT_M)).frame(pose)

    assert not np.array_equal(over_the_plateau, _camera(world, None).frame(pose))


def test_the_ground_is_drawn_the_same_whichever_window_of_imagery_it_is_cut_from() -> None:
    world = _textured_world()
    pose = _over_the_origin(
        east_m=ANOTHER_WINDOW_S_CENTRE_EAST_M, heading_deg=HEADING_DEG, bank_deg=BANK_DEG)
    flown_here = _camera(world, _RollingGround())
    flown_here.frame(_over_the_origin())

    from_the_window_cut_over_the_origin = flown_here.frame(pose)
    from_a_window_of_its_own = _camera(world, _RollingGround()).frame(pose)

    apart = np.abs(from_the_window_cut_over_the_origin.astype(np.int16)
                   - from_a_window_of_its_own.astype(np.int16))
    assert int(apart.max()) <= INTERPOLATION_ROUNDING_LEVELS


def test_the_terrain_is_read_once_for_the_ground_a_flight_banks_and_moves_over() -> None:
    terrain = _RampToAPlateau(PLATEAU_HEIGHT_M)
    camera = _camera(_textured_world(), terrain)

    for step, bank_deg in enumerate(BANKS_FLOWN_DEG):
        camera.frame(_over_the_origin(
            east_m=step * STEP_EAST_M, heading_deg=HEADING_DEG, bank_deg=bank_deg))

    assert terrain.asked == 1, "the terrain under a window of imagery is cut with the window"
