"""A world's ground in the colour of a season. Sentinel-2's picture of the ground on a chosen
day gives the colour of everything it can tell apart; the world's own imagery, many times
finer, keeps the detail."""
from __future__ import annotations

import csv
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import cast

import numpy as np

from .arrays import Float32Array, FloatArray, UInt8Array
from .conditions import CAMERA_GAMMA
from .geotiff import TiledGeoTiff
from .map_tiles import GroundSquare
from .places import METRES_PER_DEGREE, GroundBounds
from .sentinel import Sentinel2, SentinelPicture
from .web import Web
from .world_folder import FILENAME_COLUMN, TILES_FILE

SEASON_SOURCE = "Sentinel-2 L2A true colour"
SEARCHED_DAYS_EITHER_SIDE = 30
# A day is clear when no more of the ground than this lies under cloud or its shadow.
HIDDEN_SHARE_LET_THROUGH = 0.01
# What Sentinel-2 can tell apart: two of its 10 m pixels.
COLOUR_TAKEN_COARSER_THAN_M = 20.0
GROUND_CLASSIFIED_EVERY_M = 20.0
EIGHT_BIT_WHITE = 255.0
# Detail darker than this is taken for no detail: the season's colour is drawn as it is.
DARKEST_DETAIL_FOLLOWED = 8.0
# Blending a place's colour from the pixels around it reaches this far past the place.
BLENDED_FROM_PIXELS_AROUND = 2
PIXEL_CENTRE = 0.5
NO_DATA_CLASS = 0
HIDDEN_CLASSES = (1, 3, 8, 9, 10)
"""Sentinel-2's scene classes that hide the ground: saturated or defective pixels, cloud
shadow, cloud of medium and of high probability, thin cirrus."""


@dataclass(frozen=True)
class SeasonedGround:
    """The day whose colour a world's ground took, and what that day's pictures were."""

    asked: date
    taken: date
    pictures: tuple[str, ...]
    sun_elevation_deg: float
    hidden_share: float

    def record(self) -> dict[str, object]:
        return {"source": SEASON_SOURCE, "asked": self.asked.isoformat(),
                "taken": self.taken.isoformat(), "pictures": list(self.pictures),
                "sun_elevation_deg": self.sun_elevation_deg, "hidden_share": self.hidden_share}


@dataclass(frozen=True)
class _PictureTile:
    filename: str
    ground: GroundSquare

    def bounds(self) -> GroundBounds:
        north_south_deg = self.ground.side_m / 2.0 / METRES_PER_DEGREE
        east_west_deg = north_south_deg / np.cos(np.radians(self.ground.latitude_deg))
        return GroundBounds(
            self.ground.latitude_deg - north_south_deg, self.ground.longitude_deg - east_west_deg,
            self.ground.latitude_deg + north_south_deg, self.ground.longitude_deg + east_west_deg)


@dataclass(frozen=True)
class _ClearDay:
    """A day's pictures that between them show all of a world's ground: which picture
    colours each picture tile, and the share of the ground cloud hides."""

    taken: date
    picture_of_each_tile: tuple[SentinelPicture, ...]
    hidden_share: float


def colour_of_the_season(folder: Path, day: date, web: Web, *,
                          said: Callable[[str], None] | None = None) -> SeasonedGround:
    """Colour the picture tiles of the world being created in ``folder`` as their ground was
    on the clear day nearest ``day``. ``said`` hears what is being done."""
    def say(what: str) -> None:
        if said is not None:
            said(what)

    tiles = _picture_tiles_of(folder)
    pictures = _PicturesOnTheWeb(web)
    say(f"looking for a clear Sentinel-2 picture of the ground near {day.isoformat()}")
    clear = _clear_day_nearest(day, tiles, pictures, say)
    drawn_from = sorted(set(clear.picture_of_each_tile), key=lambda picture: picture.name)
    say(f"colouring {len(tiles)} picture tiles as the ground was on "
        f"{clear.taken.isoformat()}")
    for tile, picture in zip(tiles, clear.picture_of_each_tile, strict=True):
        _write_in_the_colour_of(
            pictures.true_colour_of(picture), folder / tile.filename, tile.ground,
            folder / tile.filename)
    return SeasonedGround(
        day, clear.taken, tuple(picture.name for picture in drawn_from),
        float(np.mean([picture.sun_elevation_deg for picture in drawn_from])),
        clear.hidden_share)


def as_a_camera_shows_it(true_colour: UInt8Array | Float32Array) -> Float32Array:
    """The true-colour picture, which is linear in the ground's reflectance, encoded with a
    camera's gamma."""
    return (EIGHT_BIT_WHITE * (true_colour.astype(np.float32) / EIGHT_BIT_WHITE)
            ** (1.0 / CAMERA_GAMMA)).astype(np.float32)


def in_the_colour_of(detail: UInt8Array, colour: Float32Array,
                     metres_a_pixel: float) -> UInt8Array:
    """``detail`` with everything coarser than Sentinel-2 can tell apart taken from ``colour``,
    a picture of the same ground pixel for pixel: the colour's coarse part, made lighter and
    darker as the detail is lighter and darker than its own coarse part."""
    import cv2

    coarser_than_px = COLOUR_TAKEN_COARSER_THAN_M / metres_a_pixel
    fine = detail.astype(np.float32)
    coarse_detail = cast(Float32Array, cv2.GaussianBlur(fine, (0, 0), sigmaX=coarser_than_px))
    coarse_colour = cast(Float32Array, cv2.GaussianBlur(colour, (0, 0), sigmaX=coarser_than_px))
    followed = coarse_detail >= DARKEST_DETAIL_FOLLOWED
    lighter_or_darker = np.where(
        followed, fine / np.maximum(coarse_detail, DARKEST_DETAIL_FOLLOWED), 1.0)
    return np.clip(coarse_colour * lighter_or_darker, 0.0, EIGHT_BIT_WHITE).astype(np.uint8)


class _PicturesOnTheWeb:
    """Sentinel-2's pictures and their files, each opened once."""

    def __init__(self, web: Web) -> None:
        self._web = web
        self._opened: dict[str, TiledGeoTiff] = {}

    def taken_between(self, ground: GroundBounds, first_day: date,
                      last_day: date) -> list[SentinelPicture]:
        return Sentinel2(self._web).pictures_of(ground, first_day, last_day)

    def true_colour_of(self, picture: SentinelPicture) -> TiledGeoTiff:
        return self._file(picture.true_colour_address)

    def classification_of(self, picture: SentinelPicture) -> TiledGeoTiff:
        return self._file(picture.classification_address)

    def _file(self, address: str) -> TiledGeoTiff:
        if address not in self._opened:
            self._opened[address] = TiledGeoTiff.on(self._web, address)
        return self._opened[address]


def _picture_tiles_of(world: Path) -> list[_PictureTile]:
    with (world / TILES_FILE).open(newline="", encoding="utf-8-sig") as file:
        return [_PictureTile(row[FILENAME_COLUMN], GroundSquare(
            float(row["center_latitude"]), float(row["center_longitude"]),
            float(row["covered_meters"]))) for row in csv.DictReader(file)]


def _clear_day_nearest(day: date, tiles: Sequence[_PictureTile], pictures: _PicturesOnTheWeb,
                       say: Callable[[str], None]) -> _ClearDay:
    bounds = [tile.bounds() for tile in tiles]
    searched = timedelta(days=SEARCHED_DAYS_EITHER_SIDE)
    taken = pictures.taken_between(
        GroundBounds(min(each.south_deg for each in bounds), min(each.west_deg for each in bounds),
                     max(each.north_deg for each in bounds), max(each.east_deg for each in bounds)),
        day - searched, day + searched)
    if not taken:
        raise LookupError(
            f"no picture of the ground was taken within {SEARCHED_DAYS_EITHER_SIDE} days of "
            f"{day.isoformat()}")
    days = sorted({picture.taken.date() for picture in taken},
                  key=lambda taken_on: (abs(taken_on - day), taken_on))
    clearest: _ClearDay | None = None
    for taken_on in days:
        shown = _shown_on(taken_on, [picture for picture in taken
                                     if picture.taken.date() == taken_on], tiles, pictures)
        if shown is None:
            say(f"{taken_on.isoformat()}: the pictures miss some of the ground")
            continue
        say(f"{taken_on.isoformat()}: {shown.hidden_share:.1%} of the ground is hidden")
        if shown.hidden_share <= HIDDEN_SHARE_LET_THROUGH:
            return shown
        if clearest is None or shown.hidden_share < clearest.hidden_share:
            clearest = shown
    raise LookupError(
        f"no day within {SEARCHED_DAYS_EITHER_SIDE} days of {day.isoformat()} shows the ground "
        "clear" + ("" if clearest is None else
                   f": the clearest, {clearest.taken.isoformat()}, hides "
                   f"{clearest.hidden_share:.0%} of it"))


def _shown_on(taken_on: date, pictures_of_the_day: Sequence[SentinelPicture],
              tiles: Sequence[_PictureTile], pictures: _PicturesOnTheWeb) -> _ClearDay | None:
    """What the day's pictures show of the ground; None when no one of them holds all of
    some picture tile."""
    picture_of_each_tile: list[SentinelPicture] = []
    hidden_shares: list[float] = []
    for tile in tiles:
        places = tile.ground.places_of(
            max(1, round(tile.ground.side_m / GROUND_CLASSIFIED_EVERY_M)))
        for picture in sorted(pictures_of_the_day, key=lambda each: each.name):
            classes = _nearest_at(pictures.classification_of(picture), *places)
            if not np.any(classes == NO_DATA_CLASS):
                picture_of_each_tile.append(picture)
                hidden_shares.append(float(np.mean(np.isin(classes, HIDDEN_CLASSES))))
                break
        else:
            return None
    return _ClearDay(taken_on, tuple(picture_of_each_tile), float(np.mean(hidden_shares)))


def _nearest_at(picture: TiledGeoTiff, latitudes_deg: FloatArray,
                longitudes_deg: FloatArray) -> UInt8Array:
    """The picture's first sample at the pixel each place lies in."""
    columns, rows = (np.floor(along).astype(np.intp)
                     for along in picture.pixels_of(latitudes_deg, longitudes_deg))
    left, top = int(columns.min()), int(rows.min())
    window = picture.window(
        left, top, int(columns.max()) - left + 1, int(rows.max()) - top + 1)
    return window[rows - top, columns - left, 0]


def _write_in_the_colour_of(true_colour: TiledGeoTiff, detail_file: Path, ground: GroundSquare,
                            seasoned_file: Path) -> None:
    import cv2

    detail = cv2.imread(str(detail_file), cv2.IMREAD_COLOR)
    if detail is None:
        raise ValueError(f"{detail_file} is no picture")
    side_px = detail.shape[0]
    columns, rows = true_colour.pixels_of(*ground.places_of(side_px))
    left, top = int(np.floor(columns.min())) - BLENDED_FROM_PIXELS_AROUND, int(
        np.floor(rows.min())) - BLENDED_FROM_PIXELS_AROUND
    window = true_colour.window(
        left, top, int(np.ceil(columns.max())) - left + BLENDED_FROM_PIXELS_AROUND,
        int(np.ceil(rows.max())) - top + BLENDED_FROM_PIXELS_AROUND)
    colour = cv2.remap(
        as_a_camera_shows_it(window),
        (columns - left - PIXEL_CENTRE).astype(np.float32),
        (rows - top - PIXEL_CENTRE).astype(np.float32),
        cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)
    seasoned = in_the_colour_of(
        cast(UInt8Array, detail[..., ::-1]), cast(Float32Array, colour), ground.side_m / side_px)
    if not cv2.imwrite(str(seasoned_file), np.ascontiguousarray(seasoned[..., ::-1])):
        raise OSError(f"{seasoned_file} could not be written")

