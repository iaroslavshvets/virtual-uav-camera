"""Creating a world: another day's picture of the ground a route's camera can see, the terrain
under it, and the settings it is drawn with, in a folder named by the route and the
settings, so that asking for the same world again gives the one already made."""
from __future__ import annotations

import csv
import hashlib
import json
import math
from pathlib import Path
from typing import cast

import cv2
import numpy as np
import numpy.typing as npt
import pytest

from virtual_uav_camera.__main__ import main
from virtual_uav_camera.dated_imagery import IMAGERY_ZOOM
from virtual_uav_camera.map_tiles import MapTile
from virtual_uav_camera.mapped_ground import MappedGround
from virtual_uav_camera.places import METRES_PER_DEGREE
from virtual_uav_camera.route import route_of
from virtual_uav_camera.settings import WorldSettings
from virtual_uav_camera.terrain import TERRAIN_FOLDER, TERRAIN_ZOOM
from virtual_uav_camera.web import TheInternet, Web
from virtual_uav_camera.world import BLOCK_SIDE_MAP_TILES, CreatedWorld, create_world
from virtual_uav_camera.world_folder import ROUTE_FILE, TILES_FILE, WORLD_FILE

from .a_pretend_web import (
    MAP_TILE_SIDE_PX,
    TERRAIN_M,
    TILE_SERVER,
    TILE_SERVER_COUNTING_FROM_THE_SOUTH,
    TILE_SERVER_S_PICTURE,
    PretendWeb,
    picture_colour,
)
from .a_small_route import SETTINGS, WAYPOINTS

TILES_COLUMNS = ["tile_index", "filename", "provider", "center_latitude", "center_longitude",
                 "covered_meters", "altitude_meters", "zoom", "image_size_px", "agl_meters",
                 "crop_meters"]
FLOWN_AGL_M = 400.0
OTHER_PICTURE = 2
CURRENT_PICTURE = 3
CURRENT_RELEASE = 50
# A picture tile's centre is the corner four of its map tiles share.
JUST_SOUTH_EAST_DEG = 1e-5
OTHER_PICTURE_S_RELEASE = 30
LAUNCH = (50.78, 30.1)
FLOWN_AT_CRUISE = (50.78, 30.13)
WGS84_EQUATORIAL_RADIUS_M = 6_378_137.0
IMAGERY_METRES_A_PIXEL = (2.0 * math.pi * WGS84_EQUATORIAL_RADIUS_M
                          * math.cos(math.radians(LAUNCH[0])) / 2**IMAGERY_ZOOM / MAP_TILE_SIDE_PX)
FRAME_ROWS = 480
# The small route's camera sees 80 degrees across the rows of its frame: from here a row
# covers as much ground as a pixel of the world's own imagery, and from lower, less.
A_ROW_IS_AN_IMAGERY_PIXEL_AT_AGL_M = (
    FRAME_ROWS * IMAGERY_METRES_A_PIXEL / (2.0 * math.tan(math.radians(40.0))))
WITHIN_A_TILE_S_LATITUDE_M = 0.5
FLOWN_ABOVE_THAT_AGL_M = 500.0
OUR_SURVEY = "Our own survey"
ESRI_CREDIT = "Esri, Vantor, Earthstar Geographics, and the GIS User Community"
A_LOOK = {"time": "2026-07-10T09:00:00+00:00", "air": {"fog": 0.3}, "sensor": {"blur_px": 1.0}}


class FilesBesideTheWeb:
    """Addresses of files read from the disk, as the internet reads them; the rest from the
    pretend web."""

    def __init__(self, web: Web) -> None:
        self._web = web

    def fetched(self, address: str) -> bytes:
        if address.startswith("file:"):
            return TheInternet().fetched(address)
        return self._web.fetched(address)

    def fetched_part(self, address: str, first_byte: int, last_byte: int) -> bytes:
        return self._web.fetched_part(address, first_byte, last_byte)


class CountingWeb:
    """A web that counts what it was asked for."""

    def __init__(self, web: Web) -> None:
        self._web = web
        self.fetches = 0

    def fetched(self, address: str) -> bytes:
        self.fetches += 1
        return self._web.fetched(address)

    def fetched_part(self, address: str, first_byte: int, last_byte: int) -> bytes:
        self.fetches += 1
        return self._web.fetched_part(address, first_byte, last_byte)


def _route(tmp_path: Path, flown_agl_m: float = FLOWN_AGL_M) -> Path:
    tmp_path.mkdir(parents=True, exist_ok=True)
    route = tmp_path / "route.waypoints"
    route.write_text(
        WAYPOINTS.replace(f"\t{FLOWN_AGL_M}\t", f"\t{flown_agl_m}\t"), encoding="utf-8")
    return route


def _settings(**changed: object) -> WorldSettings:
    return WorldSettings.from_record(SETTINGS | changed)


def _created(tmp_path: Path, web: Web | None = None, flown_agl_m: float = FLOWN_AGL_M,
             settings: WorldSettings | None = None) -> CreatedWorld:
    return create_world(_route(tmp_path, flown_agl_m), settings or _settings(),
                        tmp_path / "worlds", web or PretendWeb())


def _world(tmp_path: Path, web: Web | None = None, flown_agl_m: float = FLOWN_AGL_M) -> Path:
    return _created(tmp_path, web, flown_agl_m).folder


def _tiles(world: Path) -> list[dict[str, str]]:
    with (world / TILES_FILE).open(newline="", encoding="utf-8") as file:
        return list(csv.DictReader(file))


def _record(world: Path) -> dict[str, object]:
    return cast(dict[str, object], json.loads((world / WORLD_FILE).read_text(encoding="utf-8")))


def _imagery(world: Path) -> dict[str, object]:
    return cast(dict[str, object], _record(world)["imagery"])


def _mapped(tmp_path: Path) -> MappedGround:
    settings = _settings()
    return MappedGround.of(
        settings.camera, settings.flight,
        route_of(_route(tmp_path).read_text(encoding="utf-8")),
        lambda _latitude, _longitude: float(TERRAIN_M))


def _on_a_tile(tile: dict[str, str], latitude_deg: float, longitude_deg: float) -> bool:
    half_m = float(tile["covered_meters"]) / 2.0
    north_m = (latitude_deg - float(tile["center_latitude"])) * METRES_PER_DEGREE
    east_m = ((longitude_deg - float(tile["center_longitude"])) * METRES_PER_DEGREE
              * math.cos(math.radians(latitude_deg)))
    return abs(north_m) <= half_m and abs(east_m) <= half_m


def test_the_world_lists_its_imagery_as_a_tiles_file_of_square_north_up_pictures(
        tmp_path: Path) -> None:
    world = _world(tmp_path)

    with (world / TILES_FILE).open(newline="", encoding="utf-8") as file:
        assert next(csv.reader(file)) == TILES_COLUMNS
    tiles = _tiles(world)
    assert tiles
    for index, tile in enumerate(tiles):
        assert int(tile["tile_index"]) == index
        picture = cv2.imread(str(world / tile["filename"]), cv2.IMREAD_COLOR)
        side_px = BLOCK_SIDE_MAP_TILES * MAP_TILE_SIDE_PX
        assert picture is not None and picture.shape == (side_px, side_px, 3)
        assert int(tile["image_size_px"]) == side_px
        assert int(tile["zoom"]) == IMAGERY_ZOOM
        assert float(tile["covered_meters"]) == pytest.approx(
            BLOCK_SIDE_MAP_TILES * MapTile.holding(
                float(tile["center_latitude"]) - JUST_SOUTH_EAST_DEG,
                float(tile["center_longitude"]) + JUST_SOUTH_EAST_DEG,
                IMAGERY_ZOOM).ground_square().side_m, rel=1e-3)
        assert float(tile["agl_meters"]) == pytest.approx(FLOWN_AGL_M)


def test_every_place_the_camera_can_see_lies_on_the_world_s_imagery(tmp_path: Path) -> None:
    tiles = _tiles(_world(tmp_path))

    for disc in _mapped(tmp_path).discs:
        assert any(_on_a_tile(tile, disc.latitude_deg, disc.longitude_deg) for tile in tiles)


def test_the_imagery_is_another_day_s_picture_each_map_tile_where_it_belongs(
        tmp_path: Path) -> None:
    world = _world(tmp_path)
    tile = _tiles(world)[0]
    picture = cast(npt.NDArray[np.uint8], cv2.imread(str(world / tile["filename"])))
    middle = MapTile.holding(
        float(tile["center_latitude"]) - JUST_SOUTH_EAST_DEG,
        float(tile["center_longitude"]) + JUST_SOUTH_EAST_DEG, IMAGERY_ZOOM)
    first_column = middle.x - BLOCK_SIDE_MAP_TILES // 2
    first_row = middle.y - BLOCK_SIDE_MAP_TILES // 2

    for across in range(BLOCK_SIDE_MAP_TILES):
        for down in range(BLOCK_SIDE_MAP_TILES):
            pixel = picture[down * MAP_TILE_SIDE_PX + 7, across * MAP_TILE_SIDE_PX + 7]
            assert tuple(int(level) for level in pixel) == picture_colour(
                OTHER_PICTURE, first_column + across, first_row + down)


def test_settings_that_ask_for_the_current_release_get_today_s_picture(tmp_path: Path) -> None:
    world = _created(tmp_path, settings=_settings(imagery={"release": "current"})).folder
    tile = _tiles(world)[0]
    picture = cast(npt.NDArray[np.uint8], cv2.imread(str(world / tile["filename"])))
    middle = MapTile.holding(
        float(tile["center_latitude"]) - JUST_SOUTH_EAST_DEG,
        float(tile["center_longitude"]) + JUST_SOUTH_EAST_DEG, IMAGERY_ZOOM)

    assert _imagery(world)["release"] == CURRENT_RELEASE
    assert tuple(int(level) for level in picture[7, 7]) == picture_colour(
        CURRENT_PICTURE, middle.x - BLOCK_SIDE_MAP_TILES // 2,
        middle.y - BLOCK_SIDE_MAP_TILES // 2)


def test_a_release_the_settings_name_is_the_one_drawn(tmp_path: Path) -> None:
    world = _created(tmp_path, settings=_settings(imagery={"release": 10})).folder

    assert _imagery(world)["release"] == 10


def _served_by(address: str, credit: str = OUR_SURVEY, **more: object) -> WorldSettings:
    return _settings(imagery={"source": "tile_server", "address": address, "credit": credit,
                              **more})


def _first_map_tile_s_colour(world: Path) -> tuple[tuple[int, ...], MapTile]:
    """The colour of the north-west map tile of the world's first picture tile, and that map
    tile."""
    tile = _tiles(world)[0]
    picture = cast(npt.NDArray[np.uint8], cv2.imread(str(world / tile["filename"])))
    middle = MapTile.holding(
        float(tile["center_latitude"]) - JUST_SOUTH_EAST_DEG,
        float(tile["center_longitude"]) + JUST_SOUTH_EAST_DEG, IMAGERY_ZOOM)
    north_west = MapTile(IMAGERY_ZOOM, middle.x - BLOCK_SIDE_MAP_TILES // 2,
                         middle.y - BLOCK_SIDE_MAP_TILES // 2)
    return tuple(int(level) for level in picture[7, 7]), north_west


def test_a_world_over_a_tile_server_draws_its_pictures_and_asks_nothing_of_esri(
        tmp_path: Path) -> None:
    web = PretendWeb()

    world = _created(tmp_path, web, settings=_served_by(TILE_SERVER)).folder

    colour, north_west = _first_map_tile_s_colour(world)
    assert colour == picture_colour(TILE_SERVER_S_PICTURE, north_west.x, north_west.y)
    assert not [asked for asked in web.asked if "imagery.test" in asked or "metadata" in asked
                or "wayback" in asked]
    assert _imagery(world) == {
        "source": "tile_server", "credit": OUR_SURVEY, "address": TILE_SERVER,
        "zoom": IMAGERY_ZOOM, "tiles": len(_tiles(world)), "sharper": []}
    assert {tile["provider"] for tile in _tiles(world)} == {"tile_server"}


def test_a_tile_server_that_counts_rows_from_the_south_is_asked_for_the_rows_it_counts(
        tmp_path: Path) -> None:
    world = _created(tmp_path, settings=_served_by(TILE_SERVER_COUNTING_FROM_THE_SOUTH)).folder

    colour, north_west = _first_map_tile_s_colour(world)
    assert colour == picture_colour(TILE_SERVER_S_PICTURE, north_west.x, north_west.y)


def test_a_tile_server_s_imagery_is_as_sharp_as_its_largest_zoom_and_no_sharper(
        tmp_path: Path) -> None:
    sharpest = PretendWeb(sharpest_zoom=18)

    plain = _tiles(_created(tmp_path / "plain", sharpest,
                            settings=_served_by(TILE_SERVER)).folder)
    twice_as_sharp = _tiles(_created(tmp_path / "sharper", sharpest,
                                     settings=_served_by(TILE_SERVER, largest_zoom=17)).folder)

    assert {int(tile["zoom"]) for tile in plain} == {IMAGERY_ZOOM}
    assert {int(tile["zoom"]) for tile in twice_as_sharp} == {IMAGERY_ZOOM, 17}


def test_a_world_over_imagery_of_one_s_own_reads_it_from_a_folder_of_map_tiles(
        tmp_path: Path) -> None:
    served = PretendWeb()
    _created(tmp_path / "served", served, settings=_served_by(TILE_SERVER))
    own = tmp_path / "own-tiles"
    for address in {asked for asked in served.asked if asked.startswith("https://tiles.test/")}:
        kept = own / address.removeprefix("https://tiles.test/")
        kept.parent.mkdir(parents=True, exist_ok=True)
        kept.write_bytes(served.fetched(address))

    world = _created(tmp_path / "own", FilesBesideTheWeb(PretendWeb()), settings=_served_by(
        f"{own.as_uri()}/{{z}}/{{x}}/{{y}}.png")).folder

    colour, north_west = _first_map_tile_s_colour(world)
    assert colour == picture_colour(TILE_SERVER_S_PICTURE, north_west.x, north_west.y)


def test_the_world_command_says_whose_a_tile_server_s_imagery_is(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    settings = SETTINGS | {"imagery": {"source": "tile_server", "address": TILE_SERVER,
                                       "credit": OUR_SURVEY}}

    status = main(["world", "--route", str(_route(tmp_path)),
                   "--settings", str(_settings_file(tmp_path, settings)),
                   "--worlds", str(tmp_path / "worlds"),
                   "--downloads", str(tmp_path / "downloads")], web=PretendWeb())

    assert status == 0
    said = capsys.readouterr().out
    assert TILE_SERVER in said and OUR_SURVEY in said


def _of_zoom(tiles: list[dict[str, str]], zoom: int) -> list[dict[str, str]]:
    return [tile for tile in tiles if int(tile["zoom"]) == zoom]


def test_where_a_frame_is_finer_than_the_imagery_the_world_holds_sharper_imagery_too(
        tmp_path: Path) -> None:
    world = _world(tmp_path, PretendWeb(sharpest_zoom=18))
    tiles = _tiles(world)
    as_it_was = _tiles(_world(tmp_path / "plain"))
    plain = len(as_it_was)

    assert tiles[:plain] == as_it_was, "the imagery every world holds is listed first, as it was"
    assert [int(tile["tile_index"]) for tile in tiles] == list(range(len(tiles)))
    twice_as_sharp, four_times_as_sharp = _of_zoom(tiles, 17), _of_zoom(tiles, 18)
    assert twice_as_sharp and four_times_as_sharp
    assert len(tiles) == plain + len(twice_as_sharp) + len(four_times_as_sharp)
    base_side_m = float(tiles[0]["covered_meters"])
    for sharper, share_of_the_side, seen_from_below_agl_m in (
            (twice_as_sharp, 0.5, A_ROW_IS_AN_IMAGERY_PIXEL_AT_AGL_M),
            (four_times_as_sharp, 0.25, A_ROW_IS_AN_IMAGERY_PIXEL_AT_AGL_M / 2.0)):
        for tile in sharper:
            assert float(tile["covered_meters"]) == pytest.approx(
                base_side_m * share_of_the_side, rel=1e-3)
            assert int(tile["image_size_px"]) == BLOCK_SIDE_MAP_TILES * MAP_TILE_SIDE_PX
            assert float(tile["agl_meters"]) == pytest.approx(
                seen_from_below_agl_m, abs=WITHIN_A_TILE_S_LATITUDE_M)
            assert (world / tile["filename"]).is_file()


def test_a_cruise_whose_frame_is_finer_than_the_imagery_is_flown_over_imagery_as_fine(
        tmp_path: Path) -> None:
    assert FLOWN_AGL_M < A_ROW_IS_AN_IMAGERY_PIXEL_AT_AGL_M
    tiles = _tiles(_world(tmp_path, PretendWeb(sharpest_zoom=18)))

    assert any(_on_a_tile(tile, *FLOWN_AT_CRUISE) for tile in _of_zoom(tiles, 17))
    assert any(_on_a_tile(tile, *LAUNCH) for tile in _of_zoom(tiles, 17))


def test_imagery_finer_again_lies_under_the_low_stretch_and_not_under_the_cruise(
        tmp_path: Path) -> None:
    assert FLOWN_AGL_M > A_ROW_IS_AN_IMAGERY_PIXEL_AT_AGL_M / 2.0
    tiles = _tiles(_world(tmp_path, PretendWeb(sharpest_zoom=18)))

    assert any(_on_a_tile(tile, *LAUNCH) for tile in _of_zoom(tiles, 18))
    assert not any(_on_a_tile(tile, *FLOWN_AT_CRUISE) for tile in _of_zoom(tiles, 18))


def test_a_cruise_whose_frame_is_no_finer_than_the_imagery_is_flown_over_the_world_s_own(
        tmp_path: Path) -> None:
    assert FLOWN_ABOVE_THAT_AGL_M > A_ROW_IS_AN_IMAGERY_PIXEL_AT_AGL_M
    tiles = _tiles(_world(
        tmp_path, PretendWeb(sharpest_zoom=18), flown_agl_m=FLOWN_ABOVE_THAT_AGL_M))

    assert any(_on_a_tile(tile, *LAUNCH) for tile in _of_zoom(tiles, 17))
    assert not any(_on_a_tile(tile, *FLOWN_AT_CRUISE) for tile in _of_zoom(tiles, 17))


def test_a_sharper_tile_is_the_release_s_own_picture_at_that_zoom(tmp_path: Path) -> None:
    world = _world(tmp_path, PretendWeb(sharpest_zoom=17))
    tile = _of_zoom(_tiles(world), 17)[0]
    picture = cast(npt.NDArray[np.uint8], cv2.imread(str(world / tile["filename"])))
    middle = MapTile.holding(
        float(tile["center_latitude"]) - JUST_SOUTH_EAST_DEG / 2.0,
        float(tile["center_longitude"]) + JUST_SOUTH_EAST_DEG / 2.0, 17)

    north_west = picture[7, 7]
    assert tuple(int(level) for level in north_west) == picture_colour(
        OTHER_PICTURE, middle.x - BLOCK_SIDE_MAP_TILES // 2, middle.y - BLOCK_SIDE_MAP_TILES // 2)


def test_the_world_is_as_sharp_as_the_release_holds_and_no_sharper(tmp_path: Path) -> None:
    only_twice_as_sharp = _tiles(_world(tmp_path, PretendWeb(sharpest_zoom=17)))

    assert _of_zoom(only_twice_as_sharp, 17)
    assert {int(tile["zoom"]) for tile in only_twice_as_sharp} == {IMAGERY_ZOOM, 17}


def test_a_world_whose_release_holds_nothing_sharper_is_the_plain_world(tmp_path: Path) -> None:
    tiles = _tiles(_world(tmp_path))

    assert {int(tile["zoom"]) for tile in tiles} == {IMAGERY_ZOOM}


def test_the_world_says_how_sharp_it_is_and_below_what_height(tmp_path: Path) -> None:
    world = _world(tmp_path, PretendWeb(sharpest_zoom=17))

    assert _imagery(world)["sharper"] == [{
        "zoom": 17, "tiles": len(_of_zoom(_tiles(world), 17)),
        "seen_from_below_agl_m": pytest.approx(
            A_ROW_IS_AN_IMAGERY_PIXEL_AT_AGL_M, abs=WITHIN_A_TILE_S_LATITUDE_M)}]
    assert _imagery(_world(tmp_path / "plain"))["sharper"] == []


def test_the_world_holds_the_terrain_under_its_ground(tmp_path: Path) -> None:
    world = _world(tmp_path)
    under_the_route = MapTile.holding(50.78, 30.12, TERRAIN_ZOOM)

    assert (world / TERRAIN_FOLDER
            / f"terrarium_{TERRAIN_ZOOM}_{under_the_route.x}_{under_the_route.y}.png").is_file()


def test_the_world_says_what_it_was_created_from(tmp_path: Path) -> None:
    world = _world(tmp_path)

    record = _record(world)

    assert record["route_sha256"] == hashlib.sha256(_route(tmp_path).read_bytes()).hexdigest()
    assert record["settings"] == _settings().record()
    assert _imagery(world)["source"] == "esri_wayback"
    assert _imagery(world)["credit"] == ESRI_CREDIT
    assert _imagery(world)["release"] == OTHER_PICTURE_S_RELEASE
    assert _imagery(world)["published"] == "2019-10-09"
    assert _imagery(world)["taken"] == ["2017-05-05"]
    assert _imagery(world)["current_picture_taken"] == ["2022-02-28"]
    assert _imagery(world)["zoom"] == IMAGERY_ZOOM
    assert record["season"] is None
    assert record["sun"] is None


def test_a_world_lit_at_a_moment_says_where_the_sun_stood_over_its_launch(
        tmp_path: Path) -> None:
    world = _created(tmp_path, settings=_settings(time="2026-07-10T09:00:00+00:00")).folder

    sun = cast(dict[str, float], _record(world)["sun"])

    assert 50.0 < sun["elevation_deg"] < 65.0
    assert 120.0 < sun["azimuth_deg"] < 200.0


def test_the_world_keeps_the_route_it_was_created_from(tmp_path: Path) -> None:
    world = _world(tmp_path)

    assert (world / ROUTE_FILE).read_bytes() == _route(tmp_path).read_bytes()


def test_a_world_is_named_by_its_route_and_its_settings(tmp_path: Path) -> None:
    world = _world(tmp_path)
    another_route = _world(tmp_path / "higher", flown_agl_m=FLOWN_ABOVE_THAT_AGL_M)
    another_setting = _created(tmp_path, settings=_settings(sensor={"blur_px": 2.0})).folder

    assert world.parent == tmp_path / "worlds"
    assert len({world.name, another_route.name, another_setting.name}) == 3
    assert _record(world)["name"] == world.name


def test_a_world_asked_for_again_is_the_one_already_made_and_nothing_is_fetched(
        tmp_path: Path) -> None:
    first = _created(tmp_path)
    web = CountingWeb(PretendWeb())

    again = _created(tmp_path, web)

    assert not first.reused
    assert again.reused
    assert again.folder == first.folder
    assert web.fetches == 0


def test_a_world_in_another_look_shares_its_ground_s_pictures_and_fetches_nothing(
        tmp_path: Path) -> None:
    plain = _created(tmp_path).folder
    web = CountingWeb(PretendWeb())

    looked = _created(tmp_path, web, settings=_settings(**A_LOOK)).folder

    assert looked != plain
    assert web.fetches == 0
    assert _tiles(looked) == _tiles(plain)
    for tile in _tiles(looked):
        assert (looked / tile["filename"]).samefile(plain / tile["filename"])
    assert _imagery(looked) == _imagery(plain)
    assert _record(looked)["settings"] == _settings(**A_LOOK).record()


def test_a_creation_says_what_it_is_doing_as_it_goes(tmp_path: Path) -> None:
    said: list[str] = []

    create_world(_route(tmp_path), _settings(), tmp_path / "worlds", PretendWeb(),
                 said=said.append)

    assert len(said) >= 4
    assert any("picture" in what for what in said)
    assert any("map tiles" in what for what in said)
    assert any("terrain" in what for what in said)


def test_a_route_that_cannot_be_read_leaves_no_world(tmp_path: Path) -> None:
    route = _route(tmp_path)
    route.write_text("not a waypoints file\n", encoding="utf-8")
    worlds = tmp_path / "worlds"

    with pytest.raises(ValueError, match="QGC WPL 110"):
        create_world(route, _settings(), worlds, PretendWeb())

    assert not worlds.exists() or not any(worlds.iterdir())


def _settings_file(tmp_path: Path, settings: dict[str, object]) -> Path:
    file = tmp_path / "settings.json"
    file.write_text(json.dumps(settings), encoding="utf-8")
    return file


def test_the_world_command_creates_a_world_and_says_where_and_what_it_made(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    worlds = tmp_path / "worlds"

    status = main(["world", "--route", str(_route(tmp_path)),
                   "--settings", str(_settings_file(tmp_path, SETTINGS)),
                   "--worlds", str(worlds), "--downloads", str(tmp_path / "downloads")],
                  web=PretendWeb())

    assert status == 0
    [world] = list(worlds.iterdir())
    said = capsys.readouterr().out
    assert str(world) in said and "2017-05-05" in said and "2022-02-28" in said
    assert "no sharper imagery" in said


def test_the_world_command_takes_every_setting_s_default_without_a_settings_file(
        tmp_path: Path) -> None:
    worlds = tmp_path / "worlds"

    assert main(["world", "--route", str(_route(tmp_path)), "--worlds", str(worlds),
                 "--downloads", str(tmp_path / "downloads")], web=PretendWeb()) == 0

    [world] = list(worlds.iterdir())
    assert _record(world)["settings"] == WorldSettings().record()


def test_the_world_command_says_when_the_world_was_made_before(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    command = ["world", "--route", str(_route(tmp_path)), "--worlds", str(tmp_path / "worlds"),
               "--downloads", str(tmp_path / "downloads")]
    main(command, web=PretendWeb())
    capsys.readouterr()

    assert main(command, web=PretendWeb()) == 0
    assert "made before" in capsys.readouterr().out


def test_the_world_command_keeps_what_it_downloads_for_the_next_world(tmp_path: Path) -> None:
    downloads = tmp_path / "downloads"
    command = ["world", "--route", str(_route(tmp_path)), "--downloads", str(downloads)]
    main([*command, "--worlds", str(tmp_path / "first")], web=PretendWeb())
    web = CountingWeb(PretendWeb())

    assert main([*command, "--worlds", str(tmp_path / "second")], web=web) == 0
    assert web.fetches == 0


def test_the_world_command_says_why_it_could_not_create(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    status = main(["world", "--route", str(_route(tmp_path)),
                   "--settings", str(_settings_file(tmp_path, {"lens": {}})),
                   "--worlds", str(tmp_path / "worlds"),
                   "--downloads", str(tmp_path / "downloads")], web=PretendWeb())

    assert status == 1
    assert "lens" in capsys.readouterr().err


def test_the_settings_command_writes_every_default_setting(
        capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["settings"]) == 0

    assert json.loads(capsys.readouterr().out) == WorldSettings().record()
