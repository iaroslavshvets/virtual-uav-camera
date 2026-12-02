"""Ground the world has no imagery of, as the synthetic camera shows it: a best guess from
the imagery nearest by, blurred the more the farther that imagery is, with the imagery's
texture fading out past its end and the imagery itself left as it is."""
from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np
import pytest

from virtual_uav_camera.arrays import FloatArray, UInt8Array
from virtual_uav_camera.pose import Pose
from virtual_uav_camera.synthetic_camera import (
    ArrayReader,
    SyntheticPinholeCamera,
    WorldImagery,
)
from virtual_uav_camera.unmapped_ground import (
    TEXTURE_CARRIES_ON_FOR_PX,
    with_unmapped_ground_guessed,
)
from virtual_uav_camera.world import TILES_COLUMNS

LATITUDE_DEG = 50.0
LONGITUDE_DEG = 30.0
WORLD_SIDE_PX = 1024
WORLD_METRES_PER_PIXEL = 1.0
STRIPE_WIDTH_PX = 40
RED_STRIPE = (170, 60, 50)
GREEN_STRIPE = (60, 150, 60)
TEXTURE_LEVELS = 12
CAMERA_AGL_M = 200.0
CAMERA_FOV_DEG = 60.0
CAMERA_SIDE_PX = 256
# The imagery ends under the aircraft, so the picture's eastern half sees ground with none.
FIRST_UNMAPPED_COLUMN = CAMERA_SIDE_PX // 2
COLUMNS_THE_EDGE_BLENDS_OVER = 3
COLUMN_JUST_PAST_THE_IMAGERY = FIRST_UNMAPPED_COLUMN + COLUMNS_THE_EDGE_BLENDS_OVER
COLUMN_FAR_FROM_THE_IMAGERY = CAMERA_SIDE_PX - 1
COLUMN_JUST_INSIDE_THE_IMAGERY = FIRST_UNMAPPED_COLUMN - COLUMNS_THE_EDGE_BLENDS_OVER - 1
CAMERA_PIXEL_ON_THE_GROUND_M = (
    2.0 * CAMERA_AGL_M * math.tan(math.radians(CAMERA_FOV_DEG / 2.0)) / CAMERA_SIDE_PX)
COLUMN_HALFWAY_THROUGH_THE_TEXTURE_S_FADE = FIRST_UNMAPPED_COLUMN + round(
    TEXTURE_CARRIES_ON_FOR_PX / 2.0 * WORLD_METRES_PER_PIXEL / CAMERA_PIXEL_ON_THE_GROUND_M)
TEXTURE_KEPT_JUST_PAST_THE_IMAGERY_SHARE = 0.75
TEXTURE_KEPT_HALFWAY_THROUGH_ITS_FADE_SHARES = (0.25, 0.75)
TEXTURE_KEPT_FAR_FROM_THE_IMAGERY_SHARE = 0.05
# The stripes differ least in blue, so what changes down a column of blue is the texture.
BLUE = 2
LEVEL_FLIGHT_DEG = 0.0
# Enough of a bank for the camera to follow each pixel's ray to the ground, too little to
# move the picture by a pixel.
BANK_TOO_SLIGHT_TO_MOVE_THE_PICTURE_DEG = 0.01
STRIPES_SEEN_FROM_LEVELS = 40.0
STRIPES_LEFT_FAR_FROM_THE_IMAGERY_SHARE = 0.25
SMOOTH_WITHIN_LEVELS = 3.0
ONE_COLOUR_WITHIN_LEVELS = 30.0
OTHER_GROUND_WHERE_THE_IMAGERY_ENDS = (255, 255, 255)
TILE_SIDE_PX = 64
TILE_COVERED_M = 96.0
TILE_COLOUR = (120, 160, 90)
TILE_FILE_NAME = "000.png"
PREPARED_AGL_M = 300


def _striped_imagery() -> UInt8Array:
    """Red and green stripes running east, finely textured, over the whole world."""
    rng = np.random.default_rng(7)
    rows = np.arange(WORLD_SIDE_PX)
    red_rows = (rows // STRIPE_WIDTH_PX) % 2 == 0
    stripes = np.where(red_rows[:, None, None], np.array(RED_STRIPE), np.array(GREEN_STRIPE))
    texture = rng.integers(-TEXTURE_LEVELS, TEXTURE_LEVELS + 1,
                           (WORLD_SIDE_PX, WORLD_SIDE_PX, 1))
    return (np.broadcast_to(stripes, (WORLD_SIDE_PX, WORLD_SIDE_PX, 3)) + texture).astype(
        np.uint8)


def _camera_over(world: UInt8Array) -> SyntheticPinholeCamera:
    return SyntheticPinholeCamera(
        ArrayReader(world, WORLD_METRES_PER_PIXEL, origin_lat=LATITUDE_DEG,
                    origin_lon=LONGITUDE_DEG),
        hfov_deg=CAMERA_FOV_DEG, out_px=CAMERA_SIDE_PX, blur_px=0.0, exposure_jitter=0.0,
        noise_std=0.0)


def _frame_where_the_imagery_ends(bank_deg: float,
                                  east_of_the_imagery: tuple[int, int, int] = (0, 0, 0),
                                  ) -> UInt8Array:
    """The picture from over the eastern end of the imagery, flying north: imagery in its
    western half and, unless something else lies ``east_of_the_imagery``, none in its
    eastern half."""
    world = _striped_imagery()
    world[:, WORLD_SIDE_PX // 2:] = east_of_the_imagery
    return _camera_over(world).frame(
        Pose(LATITUDE_DEG, LONGITUDE_DEG, CAMERA_AGL_M, 0.0, bank_deg, 0.0))


def _stripes_seen_in(column: UInt8Array) -> float:
    """How far apart the red and green stripes stand down one column of the picture."""
    red_over_green: FloatArray = column[:, 0].astype(np.float64) - column[:, 1]
    return float(red_over_green.std())


def _texture_seen_in(column: UInt8Array) -> float:
    """How much the imagery's fine texture changes a pixel from the one above it."""
    return float(np.abs(np.diff(column[:, BLUE].astype(np.float64))).mean())


every_way_a_frame_is_drawn = pytest.mark.parametrize(
    "bank_deg", [LEVEL_FLIGHT_DEG, BANK_TOO_SLIGHT_TO_MOVE_THE_PICTURE_DEG],
    ids=["level", "banked"])


@every_way_a_frame_is_drawn
def test_ground_without_imagery_is_guessed_from_the_imagery_beside_it(bank_deg: float) -> None:
    frame = _frame_where_the_imagery_ends(bank_deg)

    assert int(frame.max(axis=2).min()) > 0, "no pixel is black"
    assert (_stripes_seen_in(frame[:, COLUMN_JUST_PAST_THE_IMAGERY])
            > STRIPES_SEEN_FROM_LEVELS), "the stripes carry on past the imagery's end"


@every_way_a_frame_is_drawn
def test_the_guess_blurs_into_one_colour_far_from_the_imagery(bank_deg: float) -> None:
    frame = _frame_where_the_imagery_ends(bank_deg)

    just_past = frame[:, COLUMN_JUST_PAST_THE_IMAGERY]
    far: UInt8Array = frame[:, COLUMN_FAR_FROM_THE_IMAGERY]
    assert _stripes_seen_in(far) < (
        STRIPES_LEFT_FAR_FROM_THE_IMAGERY_SHARE * _stripes_seen_in(just_past))
    step_between_neighbours: FloatArray = np.abs(np.diff(far.astype(np.float64), axis=0))
    assert float(step_between_neighbours.max()) < SMOOTH_WITHIN_LEVELS
    colour_of_all_the_imagery = (np.array(RED_STRIPE) + np.array(GREEN_STRIPE)) / 2.0
    assert float(np.abs(far.mean(axis=0) - colour_of_all_the_imagery).max()) < (
        ONE_COLOUR_WITHIN_LEVELS)


@every_way_a_frame_is_drawn
def test_the_imagery_s_texture_fades_out_evenly_past_its_end(bank_deg: float) -> None:
    frame = _frame_where_the_imagery_ends(bank_deg)

    of_the_imagery = _texture_seen_in(frame[:, COLUMN_JUST_INSIDE_THE_IMAGERY])
    assert _texture_seen_in(frame[:, COLUMN_JUST_PAST_THE_IMAGERY]) > (
        TEXTURE_KEPT_JUST_PAST_THE_IMAGERY_SHARE * of_the_imagery)
    least, most = TEXTURE_KEPT_HALFWAY_THROUGH_ITS_FADE_SHARES
    assert least * of_the_imagery < _texture_seen_in(
        frame[:, COLUMN_HALFWAY_THROUGH_THE_TEXTURE_S_FADE]) < most * of_the_imagery
    assert _texture_seen_in(frame[:, COLUMN_FAR_FROM_THE_IMAGERY]) < (
        TEXTURE_KEPT_FAR_FROM_THE_IMAGERY_SHARE * of_the_imagery)


def test_a_black_speck_of_the_imagery_stays_as_it_is() -> None:
    mosaic = _striped_imagery()
    mosaic[:, WORLD_SIDE_PX // 2:] = 0
    speck = (WORLD_SIDE_PX // 4, WORLD_SIDE_PX // 4)
    mosaic[speck] = 0

    guessed = with_unmapped_ground_guessed(mosaic)

    imagery = np.s_[:, :WORLD_SIDE_PX // 2]
    np.testing.assert_array_equal(guessed[imagery], mosaic[imagery])
    assert int(guessed[:, WORLD_SIDE_PX // 2:].max(axis=2).min()) > 0


@every_way_a_frame_is_drawn
def test_the_imagery_is_drawn_as_it_is_whatever_lies_past_its_end(bank_deg: float) -> None:
    beside_ground_without_imagery = _frame_where_the_imagery_ends(bank_deg)
    beside_other_ground = _frame_where_the_imagery_ends(
        bank_deg, east_of_the_imagery=OTHER_GROUND_WHERE_THE_IMAGERY_ENDS)

    imagery = np.s_[:, :FIRST_UNMAPPED_COLUMN - COLUMNS_THE_EDGE_BLENDS_OVER]
    np.testing.assert_array_equal(
        beside_ground_without_imagery[imagery], beside_other_ground[imagery])


def test_the_mosaic_s_last_pixels_are_as_bright_as_the_imagery_they_end(tmp_path: Path) -> None:
    tile: UInt8Array = np.full((TILE_SIDE_PX, TILE_SIDE_PX, 3), TILE_COLOUR, np.uint8)
    assert cv2.imwrite(str(tmp_path / TILE_FILE_NAME), cv2.cvtColor(tile, cv2.COLOR_RGB2BGR))
    (tmp_path / "tiles.csv").write_text(
        f"{','.join(TILES_COLUMNS)}\n0,{TILE_FILE_NAME},synthetic,{LATITUDE_DEG:.6f},{LONGITUDE_DEG:.6f},"
        f"{TILE_COVERED_M:.0f},500,16,{TILE_SIDE_PX},{PREPARED_AGL_M}\n")
    reader = WorldImagery(tmp_path)

    around_the_tile = reader.crop_satellite(
        *reader.lonlat_to_pixel(LONGITUDE_DEG, LATITUDE_DEG), 2 * TILE_SIDE_PX)

    with_imagery = around_the_tile[around_the_tile.max(axis=2) > 0]
    assert with_imagery.size > 0
    assert (with_imagery == np.array(TILE_COLOUR)).all()
