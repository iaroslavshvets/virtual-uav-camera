"""A world in the colour of a season: Sentinel-2's picture of its ground on a chosen day
gives the colour, the world's own imagery keeps the fine detail."""
from __future__ import annotations

import csv
import json
from datetime import date
from pathlib import Path
from typing import cast

import cv2
import numpy as np
import pytest

from virtual_uav_camera.__main__ import main
from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.map_tiles import GroundSquare, MapTile
from virtual_uav_camera.season import as_a_camera_shows_it, in_the_colour_of
from virtual_uav_camera.terrain import TERRAIN_FOLDER
from virtual_uav_camera.utm import UtmZone
from virtual_uav_camera.world_folder import TILES_FILE, WORLD_FILE

from .a_pretend_sentinel import (
    AUTUMN_BROWN,
    AUTUMN_BROWN_ON_A_CAMERA,
    EPSG,
    MIDDLE_OF_THE_GROUND_M,
    OVERLAP_EITHER_SIDE_M,
    SUMMER_GREEN,
    SUMMER_GREEN_ON_A_CAMERA,
    PretendGroundAndSentinel,
    PretendPicture,
    PretendSentinel,
    a_picture_taken,
)
from .a_pretend_web import PretendWeb
from .a_small_route import SETTINGS, WAYPOINTS, a_small_world

ASKED = date(2026, 7, 10)
COLOUR_WITHIN = 2.0
A_WISP_OF_CLOUD = 0.004


def _seasoned(tmp_path: Path, *pictures: PretendPicture) -> Path:
    return a_small_world(tmp_path, _web(*pictures), season=ASKED.isoformat())


def _web(*pictures: PretendPicture) -> PretendGroundAndSentinel:
    return PretendGroundAndSentinel(PretendSentinel(*pictures), PretendWeb())


def _tiles(world: Path) -> list[dict[str, str]]:
    with (world / TILES_FILE).open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def _colour_of(world: Path, tile: dict[str, str]) -> tuple[float, float, float]:
    picture = cast(UInt8Array, cv2.imread(str(world / tile["filename"]), cv2.IMREAD_COLOR))
    blue, green, red = (float(level) for level in picture.reshape(-1, 3).mean(axis=0))
    return red, green, blue


def _season(world: Path) -> dict[str, object]:
    return cast(dict[str, object], json.loads(
        (world / WORLD_FILE).read_text(encoding="utf-8"))["season"])


def test_a_world_takes_the_colour_of_the_clear_picture_taken_nearest_the_day(
        tmp_path: Path) -> None:
    seasoned = _seasoned(
        tmp_path,
        a_picture_taken(date(2026, 6, 25), AUTUMN_BROWN),
        a_picture_taken(date(2026, 7, 8), AUTUMN_BROWN, cloud_share=1.0),
        a_picture_taken(date(2026, 7, 13), SUMMER_GREEN))

    for tile in _tiles(seasoned):
        assert _colour_of(seasoned, tile) == pytest.approx(
            SUMMER_GREEN_ON_A_CAMERA, abs=COLOUR_WITHIN)
    assert _season(seasoned) == {
        "source": "Sentinel-2 L2A true colour",
        "asked": "2026-07-10",
        "taken": "2026-07-13",
        "pictures": ["picture-of-2026-07-13"],
        "sun_elevation_deg": 58.7,
        "hidden_share": 0.0,
    }


def test_of_two_clear_days_as_near_the_earlier_is_the_picture_taken(tmp_path: Path) -> None:
    seasoned = _seasoned(
        tmp_path, a_picture_taken(date(2026, 7, 13)), a_picture_taken(date(2026, 7, 7)))

    assert _season(seasoned)["taken"] == "2026-07-07"


def test_a_wisp_of_cloud_over_the_ground_is_let_through(tmp_path: Path) -> None:
    seasoned = _seasoned(
        tmp_path, a_picture_taken(date(2026, 7, 9), cloud_share=A_WISP_OF_CLOUD),
        a_picture_taken(date(2026, 7, 20), cloud_share=0.0))

    assert _season(seasoned)["taken"] == "2026-07-09"
    assert 0.0 < cast(float, _season(seasoned)["hidden_share"]) <= 0.01


def test_a_day_whose_pictures_miss_some_of_the_ground_is_passed_over(tmp_path: Path) -> None:
    seasoned = _seasoned(
        tmp_path, a_picture_taken(date(2026, 7, 9), held_to_m=MIDDLE_OF_THE_GROUND_M),
        a_picture_taken(date(2026, 7, 20)))

    assert _season(seasoned)["taken"] == "2026-07-20"


def test_each_tile_is_coloured_by_the_picture_of_the_day_that_holds_all_of_it(
        tmp_path: Path) -> None:
    seasoned = _seasoned(
        tmp_path,
        a_picture_taken(date(2026, 7, 9), SUMMER_GREEN, name="western",
                        held_to_m=MIDDLE_OF_THE_GROUND_M + OVERLAP_EITHER_SIDE_M),
        a_picture_taken(date(2026, 7, 9), AUTUMN_BROWN, name="eastern",
                        held_from_m=MIDDLE_OF_THE_GROUND_M - OVERLAP_EITHER_SIDE_M))

    tiles = sorted(_tiles(seasoned), key=lambda tile: float(tile["center_longitude"]))
    assert _colour_of(seasoned, tiles[0]) == pytest.approx(
        SUMMER_GREEN_ON_A_CAMERA, abs=COLOUR_WITHIN)
    assert _colour_of(seasoned, tiles[-1]) == pytest.approx(
        AUTUMN_BROWN_ON_A_CAMERA, abs=COLOUR_WITHIN)
    assert _season(seasoned)["pictures"] == ["eastern", "western"]


def test_what_the_season_s_picture_shows_lies_where_it_is_on_the_ground(tmp_path: Path) -> None:
    dark_blue, bright_blue = (30, 30, 40), (30, 30, 220)
    seasoned = _seasoned(tmp_path, a_picture_taken(
        date(2026, 7, 9), dark_blue,
        another_colour_east_of=(MIDDLE_OF_THE_GROUND_M, bright_blue)))

    row_inside_a_map_tile = 384
    crossed = 0
    for tile in _tiles(seasoned):
        side_px = int(tile["image_size_px"])
        ground = GroundSquare(float(tile["center_latitude"]), float(tile["center_longitude"]),
                              float(tile["covered_meters"]))
        latitudes_deg, longitudes_deg = ground.places_of(side_px)
        eastings_m, _ = UtmZone.of_epsg(EPSG).eastings_and_northings_m(
            latitudes_deg[row_inside_a_map_tile], longitudes_deg[row_inside_a_map_tile])
        colour_changes_at = int(np.searchsorted(eastings_m, MIDDLE_OF_THE_GROUND_M))
        if not side_px // 4 < colour_changes_at < 3 * side_px // 4:
            continue
        picture = cast(UInt8Array, cv2.imread(str(seasoned / tile["filename"])))
        blue = picture[row_inside_a_map_tile, :, 0].astype(np.float64)
        halfway = (blue[:side_px // 8].mean() + blue[-side_px // 8:].mean()) / 2.0
        assert int(np.argmax(blue >= halfway)) == pytest.approx(colour_changes_at, abs=1.5)
        crossed += 1
    assert crossed


def test_when_no_day_near_is_clear_the_clearest_is_named_and_no_world_is_left(
        tmp_path: Path) -> None:
    with pytest.raises(LookupError, match="2026-07-12"):
        _seasoned(tmp_path, a_picture_taken(date(2026, 7, 9), cloud_share=1.0),
                  a_picture_taken(date(2026, 7, 12), cloud_share=0.5))

    assert not any((tmp_path / "worlds").iterdir())


def test_when_no_picture_was_taken_near_the_day_that_is_said(tmp_path: Path) -> None:
    with pytest.raises(LookupError, match="no picture"):
        _seasoned(tmp_path)


def test_pictures_are_looked_for_a_month_either_side_of_the_day(tmp_path: Path) -> None:
    web = _web(a_picture_taken(date(2026, 7, 13)))

    a_small_world(tmp_path, web, season=ASKED.isoformat())

    assert web.sentinel.searched[0]["datetime"] == (
        "2026-06-10T00:00:00+00:00/2026-08-09T23:59:59+00:00")


def test_a_world_in_a_season_is_the_world_without_one_in_everything_but_its_colour(
        tmp_path: Path) -> None:
    plain = a_small_world(tmp_path / "plain", PretendWeb())
    seasoned = _seasoned(tmp_path / "seasoned", a_picture_taken(date(2026, 7, 13)))

    assert (seasoned / TILES_FILE).read_bytes() == (plain / TILES_FILE).read_bytes()
    terrain = sorted(path.name for path in (plain / TERRAIN_FOLDER).iterdir())
    assert terrain and sorted(
        path.name for path in (seasoned / TERRAIN_FOLDER).iterdir()) == terrain
    plain_record = json.loads((plain / WORLD_FILE).read_text(encoding="utf-8"))
    seasoned_record = json.loads((seasoned / WORLD_FILE).read_text(encoding="utf-8"))
    assert seasoned_record["imagery"] == plain_record["imagery"]
    assert plain_record["season"] is None


def test_a_world_in_another_look_keeps_its_season_s_colour(tmp_path: Path) -> None:
    web = _web(a_picture_taken(date(2026, 7, 13), SUMMER_GREEN))
    seasoned = a_small_world(tmp_path, web, season=ASKED.isoformat())

    looked = a_small_world(tmp_path, web, season=ASKED.isoformat(), air={"fog": 0.4})

    assert looked != seasoned
    for tile in _tiles(looked):
        assert _colour_of(looked, tile) == pytest.approx(
            SUMMER_GREEN_ON_A_CAMERA, abs=COLOUR_WITHIN)
    assert _season(looked) == _season(seasoned)


def test_the_pixels_of_a_picture_tile_lie_where_its_map_tiles_put_them() -> None:
    north_west = MapTile(16, 38250, 22080)
    side_map_tiles, side_px = 4, 1024

    latitudes_deg, longitudes_deg = north_west.ground_square(side_map_tiles).places_of(side_px)

    for row, column in ((0, 0), (255, 256), (511, 512), (1023, 1023)):
        assert MapTile.holding(
            float(latitudes_deg[row, column]), float(longitudes_deg[row, column]), 16) == MapTile(
                16, north_west.x + column // 256, north_west.y + row // 256)


def _checkered(dark: int, bright: int, side_px: int = 512, square_px: int = 2) -> UInt8Array:
    rows, columns = np.mgrid[0:side_px, 0:side_px]
    checks = ((rows // square_px + columns // square_px) % 2).astype(bool)
    return np.repeat(np.where(checks, bright, dark)[..., None], 3, axis=2).astype(np.uint8)


def test_coarse_colour_is_the_season_s_and_fine_detail_the_world_s() -> None:
    detail = _checkered(dark=80, bright=120)
    colour = np.full((512, 512, 3), (200.0, 100.0, 50.0), np.float32)

    seasoned = in_the_colour_of(detail, colour, metres_a_pixel=1.5).astype(np.float64)

    inside = seasoned[100:400, 100:400]
    assert inside.reshape(-1, 3).mean(axis=0) == pytest.approx((200.0, 100.0, 50.0), abs=2.0)
    bright, dark = inside[..., 1].max(), inside[..., 1].min()
    assert bright / dark == pytest.approx(120.0 / 80.0, rel=0.05)


def test_what_the_season_s_picture_shows_at_its_own_scale_is_drawn() -> None:
    detail = np.full((512, 512, 3), 100, np.uint8)
    colour = np.full((512, 512, 3), 50.0, np.float32)
    colour[:, 256:] = 200.0

    seasoned = in_the_colour_of(detail, colour, metres_a_pixel=1.5)

    assert seasoned[:, :200].mean() == pytest.approx(50.0, abs=1.0)
    assert seasoned[:, 312:].mean() == pytest.approx(200.0, abs=1.0)


def test_ground_the_world_s_imagery_shows_black_stays_in_the_season_s_colour() -> None:
    detail = np.zeros((128, 128, 3), np.uint8)
    colour = np.full((128, 128, 3), 90.0, np.float32)

    seasoned = in_the_colour_of(detail, colour, metres_a_pixel=1.5)

    assert seasoned.mean() == pytest.approx(90.0, abs=1.0)


def test_a_true_colour_picture_is_shown_as_a_camera_shows_it() -> None:
    linear_in_reflectance = np.array([[[0, 60, 255]]], np.uint8)

    shown = as_a_camera_shows_it(linear_in_reflectance)

    assert shown[0, 0] == pytest.approx((0.0, 132.1, 255.0), abs=0.1)


def test_the_world_command_says_which_day_s_picture_the_season_took(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    route, settings = tmp_path / "route.waypoints", tmp_path / "settings.json"
    route.write_text(WAYPOINTS, encoding="utf-8")
    settings.write_text(json.dumps(SETTINGS | {"season": "2026-07-10"}), encoding="utf-8")

    status = main(["world", "--route", str(route), "--settings", str(settings),
                   "--worlds", str(tmp_path / "worlds"),
                   "--downloads", str(tmp_path / "downloads")],
                  _web(a_picture_taken(date(2026, 7, 13))))

    assert status == 0
    said = capsys.readouterr().out
    assert "in the colour of 2026-07-13" in said


def test_the_world_command_refuses_a_season_it_cannot_read(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    route, settings = tmp_path / "route.waypoints", tmp_path / "settings.json"
    route.write_text(WAYPOINTS, encoding="utf-8")
    settings.write_text(json.dumps({"season": "mid-July"}), encoding="utf-8")

    status = main(["world", "--route", str(route), "--settings", str(settings),
                   "--worlds", str(tmp_path / "worlds"),
                   "--downloads", str(tmp_path / "downloads")], _web())

    assert status == 1
    assert "mid-July" in capsys.readouterr().err
