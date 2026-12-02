"""Creating a world: a picture of the ground a route's camera can see (by default another
day's than the current one), the terrain under it, and the settings its frames are drawn
with, in a folder of its own.

A world is named by its route and its settings, so asking for one that was made before gives
that one, and nothing is fetched. A world whose ground's settings are another world's (it
differs only in its look) shares that world's pictures instead of making them again.
"""
from __future__ import annotations

import hashlib
import json
import os
import shutil
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import NotRequired, TypedDict, cast

import numpy as np
import numpy.typing as npt

from .dated_imagery import Place
from .ground_imagery import GroundImagery, ground_imagery
from .map_tiles import MAP_TILE_SIDE_PX, MapTile, map_tiles_touching
from .mapped_ground import MappedGround, height_a_view_is_seen_from_m
from .route import RoutePoint, route_of
from .season import colour_of_the_season
from .settings import WorldSettings
from .sun import Sun
from .terrain import TERRAIN_FOLDER, TERRAIN_ZOOM, Terrain
from .web import Web
from .world_folder import (
    BEING_CREATED_SUFFIX,
    IMAGERY_ZOOM,
    ROUTE_FILE,
    TILES_COLUMNS,
    TILES_FILE,
    WORLD_FILE,
)

WORLD_FORMAT = 1
WORLD_NAME_CHARACTERS = 16
NOT_STATED = ""
# Picture tiles are blocks of map tiles that share their outermost row and column with their
# neighbours, so a renderer that feathers tile edges always has a tile's inside to draw from.
BLOCK_SIDE_MAP_TILES = 4
BLOCK_STRIDE_MAP_TILES = BLOCK_SIDE_MAP_TILES - 1
PLACES_ASKED_FOR_ANOTHER_PICTURE = 5
FETCHES_AT_ONCE = 6
#: What the ground's pictures are, as one world tells it to another that shares them.
GROUND_RECORDS = ("imagery", "terrain", "season")

Said = Callable[[str], None]


class SharperRecord(TypedDict):
    zoom: int
    tiles: int
    seen_from_below_agl_m: float


class ImageryRecord(TypedDict):
    source: str
    credit: str
    zoom: int
    tiles: int
    sharper: list[SharperRecord]
    address: NotRequired[str]
    release: NotRequired[int]
    published: NotRequired[str]
    taken: NotRequired[list[str]]
    current_picture_taken: NotRequired[list[str]]


class SeasonRecord(TypedDict):
    source: str
    asked: str
    taken: str
    pictures: list[str]
    sun_elevation_deg: float
    hidden_share: float


@dataclass(frozen=True)
class SharperImagery:
    """Imagery one zoom or more finer than the world's own, held where the route sees the
    ground from below a height: there a row of the camera's frame covers less ground than a
    pixel of the zoom before, which is too coarse for it."""

    zoom: int
    seen_from_below_agl_m: float
    blocks: tuple[MapTile, ...]

    def record(self) -> SharperRecord:
        return {"zoom": self.zoom, "tiles": len(self.blocks),
                "seen_from_below_agl_m": self.seen_from_below_agl_m}


@dataclass(frozen=True)
class CreatedWorld:
    """A world, and whether it had been made before and was given as it was."""

    folder: Path
    reused: bool

    @property
    def record(self) -> dict[str, object]:
        return world_record(self.folder)

    @property
    def imagery(self) -> ImageryRecord:
        return cast(ImageryRecord, self.record["imagery"])

    @property
    def season(self) -> SeasonRecord | None:
        return cast(SeasonRecord | None, self.record["season"])


def world_record(folder: Path) -> dict[str, object]:
    """What a world says it was created from and with."""
    if not (folder / WORLD_FILE).is_file():
        raise ValueError(f"{folder} is no world: it holds no {WORLD_FILE}")
    return cast(dict[str, object], json.loads((folder / WORLD_FILE).read_text(encoding="utf-8")))


def settings_of(folder: Path) -> WorldSettings:
    return WorldSettings.from_record(world_record(folder)["settings"])


def route_points_of(folder: Path) -> list[RoutePoint]:
    return route_of((folder / ROUTE_FILE).read_text(encoding="utf-8"))


def create_world(route_file: Path, settings: WorldSettings, worlds: Path, web: Web, *,
                 said: Said | None = None) -> CreatedWorld:
    """The world of the route in ``route_file`` with ``settings``, in a folder of ``worlds``
    named by the two: the one made before when there is one, else made now. Nothing is left
    in ``worlds`` unless the whole world was made. ``said`` hears what is being done."""
    def say(what: str) -> None:
        if said is not None:
            said(what)

    route_text = route_file.read_bytes()
    name = world_name(route_text, settings)
    folder = worlds / name
    if (folder / WORLD_FILE).is_file():
        return CreatedWorld(folder, reused=True)
    route = route_of(route_text.decode("utf-8"))
    ground = _named(route_text, settings.ground_record())
    being_created = folder.with_name(folder.name + BEING_CREATED_SUFFIX)
    if being_created.exists():
        shutil.rmtree(being_created)
    being_created.mkdir(parents=True)
    try:
        sharing = _world_with_the_ground(worlds, ground)
        if sharing is None:
            ground_records = _made_ground(route, settings, being_created, web, say)
        else:
            say(f"sharing the ground's pictures of the world {sharing.name}")
            ground_records = _shared_ground(sharing, being_created)
        sun = None if settings.look.time is None else Sun.over(
            route[0].latitude_deg, route[0].longitude_deg, settings.look.time)
        (being_created / ROUTE_FILE).write_bytes(route_text)
        (being_created / WORLD_FILE).write_text(json.dumps({
            "format": WORLD_FORMAT,
            "name": name,
            "route_sha256": hashlib.sha256(route_text).hexdigest(),
            "ground_sha256": ground,
            "settings": settings.record(),
            **ground_records,
            "sun": None if sun is None else {
                "elevation_deg": sun.elevation_deg, "azimuth_deg": sun.azimuth_deg},
        }, indent=2) + "\n", encoding="utf-8")
        being_created.rename(folder)
    except BaseException:
        shutil.rmtree(being_created, ignore_errors=True)
        raise
    return CreatedWorld(folder, reused=False)


def world_name(route_text: bytes, settings: WorldSettings) -> str:
    """The name of the world of a route with these settings."""
    return _named(route_text, settings.record())[:WORLD_NAME_CHARACTERS]


def _named(route_text: bytes, settings: dict[str, object]) -> str:
    named = hashlib.sha256(route_text)
    named.update(json.dumps({"format": WORLD_FORMAT, "settings": settings},
                            sort_keys=True).encode("utf-8"))
    return named.hexdigest()


def _world_with_the_ground(worlds: Path, ground: str) -> Path | None:
    for world in sorted(worlds.iterdir()):
        if world.name.endswith(BEING_CREATED_SUFFIX) or not (world / WORLD_FILE).is_file():
            continue
        if world_record(world).get("ground_sha256") == ground:
            return world
    return None


def _shared_ground(world: Path, being_created: Path) -> dict[str, object]:
    """Link the pictures and the terrain of ``world`` into the world being created, copying
    them only where the disk cannot link."""
    shutil.copyfile(world / TILES_FILE, being_created / TILES_FILE)
    for picture in world.glob("*.png"):
        _linked(picture, being_created / picture.name)
    if (world / TERRAIN_FOLDER).is_dir():
        (being_created / TERRAIN_FOLDER).mkdir()
        for tile in (world / TERRAIN_FOLDER).iterdir():
            _linked(tile, being_created / TERRAIN_FOLDER / tile.name)
    record = world_record(world)
    return {name: record.get(name) for name in GROUND_RECORDS}


def _linked(file: Path, link: Path) -> None:
    try:
        os.link(file, link)
    except OSError:
        shutil.copyfile(file, link)


def _made_ground(route: list[RoutePoint], settings: WorldSettings, being_created: Path,
                 web: Web, say: Said) -> dict[str, object]:
    say("reading the route and the terrain under it")
    terrain = Terrain(web)
    ground = MappedGround.of(settings.camera, settings.flight, route, terrain.elevation_m_at)
    say("choosing the picture of the ground the camera can see")
    imagery = ground_imagery(settings.imagery, web, _places_along(ground))
    blocks = _blocks_touching(ground, IMAGERY_ZOOM)
    say("looking for sharper imagery where a frame is finer than the world's own")
    sharper = _sharper_imagery(imagery, ground, settings, route[0])

    def fetch(tile: MapTile) -> bytes:
        return imagery.picture(tile)

    map_tiles = sorted({
        tile for block in (*blocks, *(block for level in sharper for block in level.blocks))
        for tile in _map_tiles_of(block)})
    say(f"fetching {len(map_tiles)} map tiles {imagery.described()}")
    with ThreadPoolExecutor(max_workers=FETCHES_AT_ONCE) as fetchers:
        list(fetchers.map(fetch, map_tiles))
    seen_from_below_agl_m = [
        (block, ground.highest_agl_m) for block in blocks] + [
        (block, level.seen_from_below_agl_m) for level in sharper for block in level.blocks]
    say(f"writing {len(seen_from_below_agl_m)} picture tiles")
    rows = [",".join(TILES_COLUMNS)]
    for index, (block, prepared_for_agl_m) in enumerate(seen_from_below_agl_m):
        name = f"{index:03d}.png"
        (being_created / name).write_bytes(_stitched(
            [imagery.picture(tile) for tile in _map_tiles_of(block)]))
        square = block.ground_square(BLOCK_SIDE_MAP_TILES)
        rows.append(",".join((
            f"{index:03d}", name, imagery.provider,
            f"{square.latitude_deg:.7f}", f"{square.longitude_deg:.7f}",
            f"{square.side_m:.3f}", NOT_STATED, str(block.zoom),
            str(BLOCK_SIDE_MAP_TILES * MAP_TILE_SIDE_PX), f"{prepared_for_agl_m:.1f}",
            NOT_STATED)))
    (being_created / TILES_FILE).write_text("\n".join(rows) + "\n", encoding="utf-8")
    say("writing the terrain tiles under that ground")
    terrain_tiles = terrain.keep_under(ground, being_created)
    season = None if settings.season is None else colour_of_the_season(
        being_created, settings.season, web, said=say)
    imagery_record = cast(ImageryRecord, imagery.record() | {
        "zoom": IMAGERY_ZOOM,
        "tiles": len(blocks),
        "sharper": [level.record() for level in sharper],
    })
    return {
        "imagery": imagery_record,
        "terrain": {"source": "Terrarium", "zoom": TERRAIN_ZOOM, "tiles": terrain_tiles},
        "season": None if season is None else season.record(),
    }


def _blocks_touching(ground: MappedGround, zoom: int) -> list[MapTile]:
    """The north-west map tiles of the picture tiles that between them hold the ground."""
    return sorted({
        MapTile(zoom, tile.x // BLOCK_STRIDE_MAP_TILES * BLOCK_STRIDE_MAP_TILES,
                tile.y // BLOCK_STRIDE_MAP_TILES * BLOCK_STRIDE_MAP_TILES)
        for tile in map_tiles_touching(ground, zoom)})


def _sharper_imagery(imagery: GroundImagery, ground: MappedGround, settings: WorldSettings,
                     launch: RoutePoint) -> tuple[SharperImagery, ...]:
    """The picture tiles one zoom finer wherever the route sees the ground from below the
    height at which a row of the frame covers a pixel of the world's own imagery, and a zoom
    finer again for each halving of that height. Each is held only where the release holds
    every map tile of it, so the world is as sharp as its imagery and no sharper."""
    sharper: list[SharperImagery] = []
    own_metres_a_pixel = MapTile.holding(
        launch.latitude_deg, launch.longitude_deg, IMAGERY_ZOOM).ground_square().side_m / (
            MAP_TILE_SIDE_PX)
    frame_rows = min(settings.camera.width_px, settings.camera.height_px)
    view_m, zoom = frame_rows * own_metres_a_pixel, IMAGERY_ZOOM + 1
    while True:
        seen_from_below_agl_m = height_a_view_is_seen_from_m(view_m, settings.camera.mount)
        low = ground.seen_from_below(seen_from_below_agl_m)
        blocks = () if low is None else tuple(
            block for block in _blocks_touching(low, zoom)
            if imagery.holds_every_tile_of(block, BLOCK_SIDE_MAP_TILES))
        if not blocks:
            return tuple(sharper)
        sharper.append(SharperImagery(zoom, seen_from_below_agl_m, blocks))
        view_m, zoom = view_m / 2.0, zoom + 1


def _places_along(ground: MappedGround) -> list[Place]:
    """A few places spread along the ground."""
    asked = min(PLACES_ASKED_FOR_ANOTHER_PICTURE, len(ground.discs))
    last = len(ground.discs) - 1
    return sorted({
        (disc.latitude_deg, disc.longitude_deg)
        for disc in (ground.discs[round(place * last / max(1, asked - 1))]
                     for place in range(asked))})


def _map_tiles_of(block: MapTile) -> list[MapTile]:
    """The block's map tiles, row by row from its north-west corner."""
    return [MapTile(block.zoom, block.x + across, block.y + down)
            for down in range(BLOCK_SIDE_MAP_TILES) for across in range(BLOCK_SIDE_MAP_TILES)]


def _stitched(pictures: list[bytes]) -> bytes:
    """One PNG of the block's map tiles side by side, as they come row by row."""
    import cv2

    decoded: list[npt.NDArray[np.uint8]] = []
    for picture in pictures:
        tile = cv2.imdecode(np.frombuffer(picture, np.uint8), cv2.IMREAD_COLOR)
        if tile is None or tile.shape != (MAP_TILE_SIDE_PX, MAP_TILE_SIDE_PX, 3):
            raise ValueError(f"a map tile is not a picture of {MAP_TILE_SIDE_PX} pixels a side")
        decoded.append(cast(npt.NDArray[np.uint8], tile))
    block: npt.NDArray[np.uint8] = np.vstack([
        np.hstack(decoded[row * BLOCK_SIDE_MAP_TILES:(row + 1) * BLOCK_SIDE_MAP_TILES])
        for row in range(BLOCK_SIDE_MAP_TILES)])
    encoded, png = cv2.imencode(".png", block)
    if not encoded:
        raise ValueError("a picture tile could not be written as PNG")
    return cast(npt.NDArray[np.uint8], png).tobytes()
