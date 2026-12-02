"""Terrain fetched for a world: Terrarium elevation tiles from the web."""
from __future__ import annotations

from pathlib import Path

import pytest

from virtual_uav_camera.map_tiles import MapTile
from virtual_uav_camera.mapped_ground import GroundDisc, MappedGround
from virtual_uav_camera.terrain import TERRAIN_ADDRESS, TERRAIN_FOLDER, TERRAIN_ZOOM, Terrain

from .a_pretend_web import TERRAIN_M, PretendWeb, terrain_tile

LATITUDE_DEG, LONGITUDE_DEG = 50.78, 30.11


class _OneTerrainTile:
    def __init__(self, tile: bytes) -> None:
        self._tile = tile

    def fetched(self, address: str) -> bytes:
        assert address.startswith(TERRAIN_ADDRESS)
        return self._tile

    def fetched_part(self, address: str, first_byte: int, last_byte: int) -> bytes:
        return self.fetched(address)[first_byte:last_byte + 1]


@pytest.mark.parametrize(("red", "green", "blue", "elevation_m"), [
    (128, 10, 0, 10.0), (127, 0, 0, -256.0), (128, 0, 128, 0.5), (0, 0, 0, -32768.0)])
def test_a_terrain_tile_s_colours_are_metres_above_sea_level(
        red: int, green: int, blue: int, elevation_m: float) -> None:
    terrain = Terrain(_OneTerrainTile(terrain_tile(red, green, blue)))

    assert terrain.elevation_m_at(LATITUDE_DEG, LONGITUDE_DEG) == pytest.approx(elevation_m)


def test_a_terrain_tile_is_fetched_once_however_often_its_ground_is_asked_about() -> None:
    web = PretendWeb()
    terrain = Terrain(web)

    for _ in range(3):
        assert terrain.elevation_m_at(LATITUDE_DEG, LONGITUDE_DEG) == pytest.approx(TERRAIN_M)

    tile = MapTile.holding(LATITUDE_DEG, LONGITUDE_DEG, TERRAIN_ZOOM)
    assert web.asked == [f"{TERRAIN_ADDRESS}/{TERRAIN_ZOOM}/{tile.x}/{tile.y}.png"]


def test_the_terrain_under_some_ground_is_kept_as_the_tiles_the_web_gave(tmp_path: Path) -> None:
    terrain = Terrain(PretendWeb())
    ground = MappedGround((GroundDisc(LATITUDE_DEG, LONGITUDE_DEG, 500.0),))

    terrain.keep_under(ground, tmp_path)

    tile = MapTile.holding(LATITUDE_DEG, LONGITUDE_DEG, TERRAIN_ZOOM)
    kept = tmp_path / TERRAIN_FOLDER / f"terrarium_{TERRAIN_ZOOM}_{tile.x}_{tile.y}.png"
    assert kept.read_bytes() == terrain_tile()
