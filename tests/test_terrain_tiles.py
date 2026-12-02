"""A camera world's terrain tiles, read back from its folder: Web Mercator tiles whose colours
are metres, blended between pixel centres and held at a tile's edge."""
from __future__ import annotations

import math
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
import pytest

from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.map_tiles import MAP_TILE_SIDE_PX as TILE_SIDE_PX
from virtual_uav_camera.terrain import TERRAIN_FILE_NAME, TERRAIN_FOLDER
from virtual_uav_camera.terrain import TERRAIN_ZOOM as ZOOM
from virtual_uav_camera.terrain_tiles import (
    TerrainTiles,
    ground_under_the_aircraft,
    terrain_tiles_of,
)

SEA_LEVEL_RED = 128
# Mid-tile at this zoom: a sweep around it stays
# inside one tile.
LATITUDE_DEG = 48.0
LONGITUDE_DEG = 37.045
LONGITUDES_ACROSS_THE_TILE_DEG = (37.0055, 37.0201, LONGITUDE_DEG, 37.0605, 37.0874)
ELEVATION_TOLERANCE_M = 1e-3
OUTSIDE_THE_TILES_DEG = (-33.0, 151.0)
ELSEWHERE_MSL_M = 127.0

Rgb = tuple[int, int, int]


def _mercator_world_x(longitude_deg: float) -> float:
    return (longitude_deg + 180.0) / 360.0 * TILE_SIDE_PX * 2**ZOOM


def _mercator_world_y(latitude_deg: float) -> float:
    sine = math.sin(math.radians(latitude_deg))
    return (0.5 - math.log((1 + sine) / (1 - sine)) / (4 * math.pi)) * TILE_SIDE_PX * 2**ZOOM


def _tile_of(latitude_deg: float, longitude_deg: float) -> tuple[int, int]:
    return (math.floor(_mercator_world_x(longitude_deg) / TILE_SIDE_PX),
            math.floor(_mercator_world_y(latitude_deg) / TILE_SIDE_PX))


def _pixel_centre_coordinate(world: float) -> float:
    """Where a Mercator coordinate falls among its tile's pixel centres, held at the tile's
    edge pixels."""
    in_tile = world - math.floor(world / TILE_SIDE_PX) * TILE_SIDE_PX
    return min(max(in_tile - 0.5, 0.0), TILE_SIDE_PX - 1.0)


def _write_tile(folder: Path, tile: tuple[int, int], rgb_at: Callable[[int, int], Rgb]) -> None:
    pixels: UInt8Array = np.zeros((TILE_SIDE_PX, TILE_SIDE_PX, 3), np.uint8)
    for row in range(TILE_SIDE_PX):
        for column in range(TILE_SIDE_PX):
            red, green, blue = rgb_at(column, row)
            pixels[row, column] = (blue, green, red)
    folder.mkdir(parents=True, exist_ok=True)
    name = TERRAIN_FILE_NAME.format(zoom=ZOOM, x=tile[0], y=tile[1])
    assert cv2.imwrite(str(folder / name), pixels)


def _tiles_holding(folder: Path, rgb_at: Callable[[int, int], Rgb]) -> TerrainTiles:
    _write_tile(folder, _tile_of(LATITUDE_DEG, LONGITUDE_DEG), rgb_at)
    return TerrainTiles(folder)


@pytest.mark.parametrize(("rgb", "elevation_m"), [
    ((128, 10, 0), 10.0),
    ((127, 0, 0), -256.0),
    ((128, 0, 128), 0.5),
    ((128, 244, 0), 244.0),
    ((0, 0, 0), -32768.0),
])
def test_a_tile_s_colours_are_metres_above_sea_level(
        tmp_path: Path, rgb: Rgb, elevation_m: float) -> None:
    terrain = _tiles_holding(tmp_path, lambda _column, _row: rgb)

    assert terrain.elevation_m_at(LATITUDE_DEG, LONGITUDE_DEG) == pytest.approx(
        elevation_m, abs=ELEVATION_TOLERANCE_M)


def test_elevation_is_blended_across_the_pixels_a_position_falls_between(tmp_path: Path) -> None:
    terrain = _tiles_holding(tmp_path, lambda column, _row: (SEA_LEVEL_RED, column, 0))

    for longitude_deg in LONGITUDES_ACROSS_THE_TILE_DEG:
        assert terrain.elevation_m_at(LATITUDE_DEG, longitude_deg) == pytest.approx(
            _pixel_centre_coordinate(_mercator_world_x(longitude_deg)), abs=ELEVATION_TOLERANCE_M)


def test_north_is_up_the_tile(tmp_path: Path) -> None:
    terrain = _tiles_holding(tmp_path, lambda _column, row: (SEA_LEVEL_RED, row, 0))

    assert terrain.elevation_m_at(LATITUDE_DEG, LONGITUDE_DEG) == pytest.approx(
        _pixel_centre_coordinate(_mercator_world_y(LATITUDE_DEG)), abs=ELEVATION_TOLERANCE_M)
    assert (terrain.elevation_m_at(LATITUDE_DEG + 0.0005, LONGITUDE_DEG)
            < terrain.elevation_m_at(LATITUDE_DEG, LONGITUDE_DEG))


def test_many_positions_are_answered_at_once_as_each_would_be_alone(tmp_path: Path) -> None:
    terrain = _tiles_holding(tmp_path, lambda column, row: (SEA_LEVEL_RED, (column + row) % 256, 0))
    latitudes_deg = np.array([[LATITUDE_DEG, LATITUDE_DEG + 0.01], [LATITUDE_DEG - 0.01, 47.99]])
    longitudes_deg = np.array([[37.01, 37.03], [LONGITUDE_DEG, 37.08]])

    elevations_m = terrain.elevations_m_at(latitudes_deg, longitudes_deg)

    assert elevations_m.shape == latitudes_deg.shape
    for index in np.ndindex(latitudes_deg.shape):
        assert elevations_m[index] == pytest.approx(
            terrain.elevation_m_at(float(latitudes_deg[index]), float(longitudes_deg[index])),
            abs=ELEVATION_TOLERANCE_M)


def test_ground_no_tile_covers_has_no_elevation(tmp_path: Path) -> None:
    terrain = _tiles_holding(tmp_path, lambda _column, _row: (SEA_LEVEL_RED, 10, 0))

    assert math.isnan(terrain.elevation_m_at(*OUTSIDE_THE_TILES_DEG))
    elevations_m = terrain.elevations_m_at(
        np.array([LATITUDE_DEG, OUTSIDE_THE_TILES_DEG[0]]),
        np.array([LONGITUDE_DEG, OUTSIDE_THE_TILES_DEG[1]]))
    assert elevations_m[0] == pytest.approx(10.0, abs=ELEVATION_TOLERANCE_M)
    assert math.isnan(float(elevations_m[1]))


def test_a_folder_with_no_terrain_tile_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        TerrainTiles(tmp_path)


def _elsewhere(_latitude_deg: float, _longitude_deg: float) -> float:
    return ELSEWHERE_MSL_M


def test_a_ground_station_output_s_terrain_tiles_lie_in_its_terrain_folder(tmp_path: Path) -> None:
    _write_tile(tmp_path / TERRAIN_FOLDER, _tile_of(LATITUDE_DEG, LONGITUDE_DEG),
                lambda _column, _row: (SEA_LEVEL_RED, 10, 0))

    terrain = terrain_tiles_of(tmp_path)

    assert terrain is not None
    assert terrain.elevation_m_at(LATITUDE_DEG, LONGITUDE_DEG) == pytest.approx(
        10.0, abs=ELEVATION_TOLERANCE_M)


def test_a_ground_station_output_prepared_without_terrain_tiles_has_none(tmp_path: Path) -> None:
    assert terrain_tiles_of(tmp_path) is None


def test_the_ground_under_the_aircraft_is_the_tiles_and_elsewhere_s_off_them(
        tmp_path: Path) -> None:
    terrain = _tiles_holding(tmp_path, lambda _column, _row: (SEA_LEVEL_RED, 10, 0))

    ground_msl_at = ground_under_the_aircraft(terrain, _elsewhere)

    assert ground_msl_at(LATITUDE_DEG, LONGITUDE_DEG) == pytest.approx(
        10.0, abs=ELEVATION_TOLERANCE_M)
    assert ground_msl_at(*OUTSIDE_THE_TILES_DEG) == ELSEWHERE_MSL_M


def test_without_terrain_tiles_the_ground_under_the_aircraft_is_elsewhere_s() -> None:
    assert ground_under_the_aircraft(None, _elsewhere)(LATITUDE_DEG, LONGITUDE_DEG) == (
        ELSEWHERE_MSL_M)
