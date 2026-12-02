"""Map tiles: the squares the web's imagery and terrain are cut into."""
from __future__ import annotations

import math

import pytest

from virtual_uav_camera.map_tiles import MapTile, map_tiles_touching
from virtual_uav_camera.mapped_ground import GroundDisc, MappedGround
from virtual_uav_camera.places import metres_between, moved

LATITUDE_DEG, LONGITUDE_DEG = 50.78, 30.11
ZOOM = 16
WEB_MERCATOR_EQUATOR_M_PER_PX = 156543.03392
MAP_TILE_SIDE_PX = 256
DISC_RADIUS_M = 900.0


def test_a_map_tile_holds_the_place_it_was_asked_for() -> None:
    tile = MapTile.holding(LATITUDE_DEG, LONGITUDE_DEG, ZOOM)
    square = tile.ground_square()

    assert metres_between(square.latitude_deg, square.longitude_deg,
                          LATITUDE_DEG, LONGITUDE_DEG) <= square.side_m * math.sqrt(0.5)


def test_a_map_tile_s_ground_is_a_square_of_its_zoom_s_pixels_at_its_latitude() -> None:
    square = MapTile.holding(LATITUDE_DEG, LONGITUDE_DEG, ZOOM).ground_square()

    assert square.side_m == pytest.approx(
        WEB_MERCATOR_EQUATOR_M_PER_PX * math.cos(math.radians(square.latitude_deg))
        / 2**ZOOM * MAP_TILE_SIDE_PX, rel=1e-6)


def test_a_place_is_found_where_it_lies_in_its_map_tile() -> None:
    tile = MapTile.holding(LATITUDE_DEG, LONGITUDE_DEG, ZOOM)
    square = tile.ground_square()

    across, down = tile.pixel_of(square.latitude_deg, square.longitude_deg)

    assert across == pytest.approx(MAP_TILE_SIDE_PX / 2.0, abs=1e-6)
    assert down == pytest.approx(MAP_TILE_SIDE_PX / 2.0, abs=1e-6)


def test_the_map_tiles_touching_some_ground_hold_every_place_of_it_and_none_far_off() -> None:
    ground = MappedGround((GroundDisc(LATITUDE_DEG, LONGITUDE_DEG, DISC_RADIUS_M),))

    tiles = map_tiles_touching(ground, ZOOM)

    for bearing_deg in range(0, 360, 15):
        for share in (0.0, 0.5, 0.99):
            latitude, longitude = moved(
                LATITUDE_DEG, LONGITUDE_DEG, math.radians(bearing_deg), DISC_RADIUS_M * share)
            assert MapTile.holding(latitude, longitude, ZOOM) in tiles
    side_m = MapTile.holding(LATITUDE_DEG, LONGITUDE_DEG, ZOOM).ground_square().side_m
    for tile in tiles:
        square = tile.ground_square()
        assert metres_between(square.latitude_deg, square.longitude_deg,
                              LATITUDE_DEG, LONGITUDE_DEG) <= DISC_RADIUS_M + side_m
