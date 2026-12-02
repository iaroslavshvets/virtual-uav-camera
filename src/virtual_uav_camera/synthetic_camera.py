"""The synthetic camera: a nadir or oblique pinhole view of a world, drawn for an aircraft's
pose.

The frame is the true camera view, not north-up: it is what a camera mounted as the settings
say would see, so whatever reads it has to fold heading, mount tilt and the aircraft's
attitude out of it, as flight software does. Image up is the aircraft's heading for a camera
that looks straight down.

A frame is made in three stages: the ground view (where each pixel's ray meets the ground,
over the world's terrain relief), the scene light (what reaches the camera through the air)
and the sensor. RESEARCH.md says how such frames compare with a real camera's.
"""
from __future__ import annotations

import csv
import math
import struct
from collections import OrderedDict
from collections.abc import Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol, TypedDict, cast

import numpy as np

from .arrays import BoolArray, Float32Array, FloatArray, IntArray, UInt8Array
from .camera_sensor import CameraSensor
from .conditions import FrameConditions
from .ground_view import (
    GROUND_DRAWN_OUT_TO_AGL,
    IMAGERY_FADES_FROM_AGL,
    BeyondTheDrawnGround,
    GroundView,
    RaysOfAView,
)
from .places import METRES_PER_DEGREE
from .pose import HORIZON_MARGIN_DEG, AircraftPose, camera_to_ned
from .scene_light import SceneLight
from .settings import (
    SENSOR_S_OWN_BLUR_PX,
    SENSOR_S_OWN_EXPOSURE_JITTER,
    SENSOR_S_OWN_NOISE_STD,
    CameraMount,
)
from .sharper_ground import ImageryReader as SatReader
from .sharper_ground import SharperGround
from .unmapped_ground import with_unmapped_ground_guessed
from .world_folder import (
    FILENAME_COLUMN,
    PREPARED_AGL_COLUMN,
    TILE_INDEX_COLUMN,
    TILES_FILE,
    ZOOM_COLUMN,
)

TILE_FEATHER_MIN_PX = 8.0
# The mosaic is blended once per cell of this side and every crop is cut from the cells, so a
# camera crossing the same ground frame after frame does not blend its tiles again.
MOSAIC_CELL_SIDE_PX = 256
TILE_FEATHER_FRACTION_OF_TILE = 0.08
# A frame is cut from one window of the mosaic, which takes seconds to cut; a window holds the
# ground the steepest view reaches from the highest height the imagery was prepared for, so no
# bank, dive or climb cuts a new one. On the pad and through the climb-out to this height the
# first frame waits only for a window holding the steepest view from here, no lower than this
# over imagery prepared for no flight.
LOWEST_AGL_A_WINDOW_IS_SIZED_FOR_M = 200.0
# The window is this much wider than the steepest view's ground, and the next one is cut on a
# thread of its own once the aircraft has used up this share of that spare room, so flying on
# never waits for a cut either.
WINDOW_SPARE_SHARE_OF_THE_STEEPEST_VIEW = 0.25
NEXT_WINDOW_CUT_AT_SPARE_SHARE_USED = 0.25
REMAP_BORDER_PX = 6
SMALLEST_WINDOW_SIDE_PX = 8
OUTSIDE_THE_WINDOW_PX = -1.0
# The terrain under a window of imagery is kept on a grid about as fine as the elevation data.
TERRAIN_CELL_M = 20.0
# Where the ground each ray meets lies is solved for one pixel in this many and blended between
# them: the terrain changes far more slowly across the picture than the imagery does.
RELIEF_SOLVED_EVERY_PX = 16
# A ray is followed down through the heights the window's terrain spans in this many steps,
# and its meeting with the ground placed between the two steps that bracket it.
RELIEF_MARCH_STEPS = 24
TERRAIN_IS_LEVEL_WITHIN_M = 0.01
# A window's average colour is taken from one of its pixels in this many, each way.
AVERAGE_COLOUR_TAKEN_EVERY_PX = 8
# A pixel's centre lies half a pixel from its edge.
PIXEL_CENTRE = 0.5
STRAIGHT_DOWN_DEG = 90.0
ANGLE_IS_ZERO_WITHIN_DEG = 1e-9
NOT_PREPARED_FOR_A_FLIGHT_AGL_M = 0.0


class PictureTile(TypedDict):
    index: int
    filename: str
    path: Path
    east: float
    south: float
    covered_m: float
    width: int
    height: int
    mpp_x: float
    mpp_y: float
    pixel_bounds: tuple[float, float, float, float]


class Terrain(Protocol):
    """The elevation of the ground above mean sea level at each position, in the shape the
    positions come in; NaN where none is known. ``TerrainTiles`` satisfies this."""

    def elevations_m_at(self, latitudes_deg: FloatArray,
                        longitudes_deg: FloatArray) -> FloatArray: ...


class ArrayReader:
    """In-memory SatReader over a plain HWC uint8 array (unit tests / synthetic worlds).
    (origin_lat, origin_lon) maps to the raster CENTRE; +x east, +y south (GeoTIFF axes)."""

    def __init__(self, img: UInt8Array, m_per_px: float | tuple[float, float],
                 origin_lat: float = 0.0, origin_lon: float = 0.0, *,
                 sharper: Sequence[SatReader] = (),
                 highest_prepared_agl_m: float = NOT_PREPARED_FOR_A_FLIGHT_AGL_M) -> None:
        self.img = img
        self._sharper = tuple(sharper)
        self._highest_prepared_agl_m = highest_prepared_agl_m
        if isinstance(m_per_px, tuple):
            self._mpp = (float(m_per_px[0]), float(m_per_px[1]))
        else:
            self._mpp = (float(m_per_px), float(m_per_px))
        self.origin_lat, self.origin_lon = origin_lat, origin_lon

    @property
    def highest_prepared_agl_m(self) -> float:
        return self._highest_prepared_agl_m

    def sharper_levels(self) -> Sequence[SatReader]:
        return self._sharper

    def lonlat_to_pixel(self, lon: float, lat: float) -> tuple[float, float]:
        px = ((lon - self.origin_lon) * METRES_PER_DEGREE
              * math.cos(math.radians(self.origin_lat)) / self._mpp[0])
        py = -(lat - self.origin_lat) * METRES_PER_DEGREE / self._mpp[1]
        return self.img.shape[1] / 2 + px, self.img.shape[0] / 2 + py

    def pixel_to_lonlat(self, x: FloatArray, y: FloatArray) -> tuple[FloatArray, FloatArray]:
        east_m = (x - self.img.shape[1] / 2) * self._mpp[0]
        south_m = (y - self.img.shape[0] / 2) * self._mpp[1]
        return (self.origin_lon + east_m / (
                    METRES_PER_DEGREE * math.cos(math.radians(self.origin_lat))),
                self.origin_lat - south_m / METRES_PER_DEGREE)

    def m_per_px(self) -> tuple[float, float]:
        return self._mpp

    def crop_satellite(self, cx: float, cy: float, side_px: int) -> UInt8Array:
        out = np.zeros((side_px, side_px, 3), np.uint8)
        x0, y0 = round(cx - side_px / 2), round(cy - side_px / 2)
        h, w = int(self.img.shape[0]), int(self.img.shape[1])
        sx0, sy0 = max(0, x0), max(0, y0)
        sx1, sy1 = min(w, x0 + side_px), min(h, y0 + side_px)
        if sx1 > sx0 and sy1 > sy0:
            out[sy0 - y0 : sy1 - y0, sx0 - x0 : sx1 - x0] = self.img[sy0:sy1, sx0:sx1]
        return out


class WorldImagery:
    """The imagery of a camera world: a georeferenced, lazy mosaic over the picture tiles
    its ``tiles.csv`` lists.

    The tiles are overlapping, north-up square pictures, not one giant picture; this reads
    them through ``SatReader`` for the camera to draw.  The mosaic
    blends overlaps with an edge feather, cell by cell, as a camera footprint first needs
    each cell; a crop is a window of it starting at the whole mosaic pixel nearest its
    corner, as ``ArrayReader`` cuts its array.  The cells under the latest crop stay
    blended, so a crop over much the same ground blends only the ground that is new to it.
    The decoded tiles a blend reads are kept apart, up to ``decoded_tiles_limit_bytes``:
    however few of them fit, no blended cell is given up for one.
    """

    DEFAULT_DECODED_TILES_LIMIT_BYTES = 256 * 1024 * 1024

    def __init__(self, world: str | Path,
                 decoded_tiles_limit_bytes: int = DEFAULT_DECODED_TILES_LIMIT_BYTES, *,
                 zoom: int | None = None) -> None:
        """The world's own imagery: the tiles of the coarsest zoom its ``tiles.csv`` lists.
        ``zoom`` reads the tiles of a finer one in their place."""
        self.root = Path(world)
        if int(decoded_tiles_limit_bytes) < 0:
            raise ValueError("decoded tiles byte limit must be non-negative")
        self._decoded_tiles_limit_bytes = int(decoded_tiles_limit_bytes)
        csv_path = self.root / TILES_FILE
        try:
            with csv_path.open(newline="", encoding="utf-8-sig") as fh:
                rows = list(csv.DictReader(fh))
        except OSError as exc:
            raise ValueError(f"cannot read the world's tiles.csv: {exc}") from exc
        if not rows:
            raise ValueError("the world's tiles.csv lists no imagery")
        zooms = sorted({int(row[ZOOM_COLUMN]) for row in rows if row.get(ZOOM_COLUMN)})
        own_zoom = zoom if zoom is not None else (zooms[0] if zooms else None)
        self._sharper_zooms = tuple(
            sharper for sharper in zooms if zoom is None and own_zoom is not None
            and sharper > own_zoom)
        self._sharper_levels: tuple[WorldImagery, ...] | None = None
        rows = [row for row in rows
                if own_zoom is None or int(row.get(ZOOM_COLUMN) or own_zoom) == own_zoom]
        if not rows:
            raise ValueError(f"the world's tiles.csv lists no imagery of zoom {zoom}")

        self.origin_lat = float(np.mean([float(row["center_latitude"]) for row in rows]))
        self.origin_lon = float(np.mean([float(row["center_longitude"]) for row in rows]))
        self._cos_lat = math.cos(math.radians(self.origin_lat))
        self._metres_per_degree = METRES_PER_DEGREE
        parsed: list[PictureTile] = []
        mpps: list[float] = []
        for row in rows:
            filename = row.get(FILENAME_COLUMN, "")
            path = self.root / filename
            if not filename or not path.is_file():
                raise ValueError(f"picture tile is missing: {filename or '<empty filename>'}")
            width, height = self._image_size(path)
            covered_m = float(row["covered_meters"])
            if covered_m <= 0 or width <= 0 or height <= 0:
                raise ValueError(f"invalid geometry for picture tile {filename}")
            east, south = self._lonlat_to_metres(
                float(row["center_longitude"]), float(row["center_latitude"]))
            parsed.append({
                "index": int(row[TILE_INDEX_COLUMN]), "filename": filename, "path": path,
                "east": east, "south": south, "covered_m": covered_m,
                "width": width, "height": height,
                "mpp_x": covered_m / width, "mpp_y": covered_m / height,
                "pixel_bounds": (0.0, 0.0, 0.0, 0.0),  # filled in once _mpp is known
            })
            mpps.extend((covered_m / width, covered_m / height))
        self._mpp = float(np.median(mpps))
        self.highest_prepared_agl_m = max(float(row[PREPARED_AGL_COLUMN]) for row in rows)
        west = min(tile["east"] - tile["covered_m"] / 2 for tile in parsed)
        north = min(tile["south"] - tile["covered_m"] / 2 for tile in parsed)
        self._west_m, self._north_m = west, north
        self.tiles = parsed
        self._decoded_tiles: OrderedDict[int, UInt8Array] = OrderedDict()
        self._decoded_tiles_bytes = 0
        self._mosaic_cells_under_the_latest_crop: dict[tuple[int, int], UInt8Array] = {}

        # Uniform bounding-box index. Corridors are long and sparse, so consulting only
        # the cells touched by a crop avoids scanning/sorting the entire route per frame.
        spans: list[float] = []
        for tile in self.tiles:
            tile_cx = (float(tile["east"]) - self._west_m) / self._mpp
            tile_cy = (float(tile["south"]) - self._north_m) / self._mpp
            half = float(tile["covered_m"]) / (2.0 * self._mpp)
            tile["pixel_bounds"] = (tile_cx - half, tile_cy - half,
                                    tile_cx + half, tile_cy + half)
            spans.append(2.0 * half)
        self._index_cell_px = max(1.0, float(np.median(spans)))
        self._spatial_cells: dict[tuple[int, int], list[PictureTile]] = {}
        for tile in self.tiles:
            tx0, ty0, tx1, ty1 = tile["pixel_bounds"]
            ix0, iy0 = (math.floor(float(tx0) / self._index_cell_px),
                        math.floor(float(ty0) / self._index_cell_px))
            ix1, iy1 = (math.floor(float(tx1) / self._index_cell_px),
                        math.floor(float(ty1) / self._index_cell_px))
            for ix in range(ix0, ix1 + 1):
                for iy in range(iy0, iy1 + 1):
                    self._spatial_cells.setdefault((ix, iy), []).append(tile)
        self.last_candidate_count = 0

    def sharper_levels(self) -> Sequence[WorldImagery]:
        """The world's imagery of each finer zoom it holds, the coarsest first."""
        if self._sharper_levels is None:
            self._sharper_levels = tuple(
                WorldImagery(self.root, self._decoded_tiles_limit_bytes, zoom=zoom)
                for zoom in self._sharper_zooms)
        return self._sharper_levels

    @staticmethod
    def _image_size(path: Path) -> tuple[int, int]:
        # PNG signature + IHDR length/type + width/height. Reading 24 bytes avoids
        # inflating every multi-megabyte tile merely to discover dimensions.
        try:
            with path.open("rb") as stream:
                header = stream.read(24)
        except OSError as exc:
            raise ValueError(f"cannot read picture tile {path.name}: {exc}") from exc
        if (len(header) != 24 or header[:8] != b"\x89PNG\r\n\x1a\n"
                or header[12:16] != b"IHDR"):
            raise ValueError(f"picture tile {path.name} is not a valid PNG")
        width, height = struct.unpack(">II", header[16:24])
        return int(width), int(height)

    def _lonlat_to_metres(self, lon: float, lat: float) -> tuple[float, float]:
        east = ((lon - self.origin_lon) * self._metres_per_degree * self._cos_lat)
        south = -(lat - self.origin_lat) * self._metres_per_degree
        return east, south

    def lonlat_to_pixel(self, lon: float, lat: float) -> tuple[float, float]:
        east, south = self._lonlat_to_metres(lon, lat)
        return (east - self._west_m) / self._mpp, (south - self._north_m) / self._mpp

    def pixel_to_lonlat(self, x: FloatArray, y: FloatArray) -> tuple[FloatArray, FloatArray]:
        east_m = x * self._mpp + self._west_m
        south_m = y * self._mpp + self._north_m
        return (self.origin_lon + east_m / (self._metres_per_degree * self._cos_lat),
                self.origin_lat - south_m / self._metres_per_degree)

    def m_per_px(self) -> tuple[float, float]:
        return self._mpp, self._mpp

    def _tile_rgb(self, tile: PictureTile) -> UInt8Array:
        """The tile's pixels, decoded again only once the tiles read since have pushed it
        past the byte limit."""
        import cv2

        index = int(tile["index"])
        kept = self._decoded_tiles.get(index)
        if kept is not None:
            self._decoded_tiles.move_to_end(index)
            return kept
        bgr = cv2.imread(str(tile["path"]), cv2.IMREAD_COLOR)
        if bgr is None:
            raise ValueError(f"cannot decode picture tile {tile['filename']}")
        rgb = cast(UInt8Array, cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))
        self._decoded_tiles[index] = rgb
        self._decoded_tiles_bytes += int(rgb.nbytes)
        while self._decoded_tiles and self._decoded_tiles_bytes > self._decoded_tiles_limit_bytes:
            _, least_recently_read = self._decoded_tiles.popitem(last=False)
            self._decoded_tiles_bytes -= int(least_recently_read.nbytes)
        return rgb

    def _mosaic_cell(self, cell_x: int, cell_y: int) -> UInt8Array:
        blended = self._mosaic_cells_under_the_latest_crop.get((cell_x, cell_y))
        if blended is not None:
            return blended
        side = MOSAIC_CELL_SIDE_PX
        return self._blend(cell_x * side, cell_y * side, side)

    def _candidate_tiles(self, x0: float, y0: float, x1: float,
                         y1: float) -> list[PictureTile]:
        ix0, iy0 = (math.floor(x0 / self._index_cell_px),
                    math.floor(y0 / self._index_cell_px))
        ix1, iy1 = (math.floor(x1 / self._index_cell_px),
                    math.floor(y1 / self._index_cell_px))
        candidates: dict[int, PictureTile] = {}
        for ix in range(ix0, ix1 + 1):
            for iy in range(iy0, iy1 + 1):
                for tile in self._spatial_cells.get((ix, iy), ()):
                    tx0, ty0, tx1, ty1 = tile["pixel_bounds"]
                    if x1 > tx0 and x0 < tx1 and y1 > ty0 and y0 < ty1:
                        candidates[int(tile["index"])] = tile
        self.last_candidate_count = len(candidates)
        return list(candidates.values())

    def crop_satellite(self, cx: float, cy: float, side_px: int) -> UInt8Array:
        side_px = int(side_px)
        if side_px <= 0:
            raise ValueError("satellite crop size must be positive")
        x0, y0 = round(cx - side_px / 2.0), round(cy - side_px / 2.0)
        cell = MOSAIC_CELL_SIDE_PX
        cells_under_the_crop = {
            (cell_x, cell_y): self._mosaic_cell(cell_x, cell_y)
            for cell_y in range(y0 // cell, (y0 + side_px - 1) // cell + 1)
            for cell_x in range(x0 // cell, (x0 + side_px - 1) // cell + 1)}
        self._mosaic_cells_under_the_latest_crop = cells_under_the_crop
        out = np.empty((side_px, side_px, 3), np.uint8)
        for (cell_x, cell_y), pixels in cells_under_the_crop.items():
            left, top = max(x0, cell_x * cell), max(y0, cell_y * cell)
            right = min(x0 + side_px, (cell_x + 1) * cell)
            bottom = min(y0 + side_px, (cell_y + 1) * cell)
            out[top - y0:bottom - y0, left - x0:right - x0] = pixels[
                top - cell_y * cell:bottom - cell_y * cell,
                left - cell_x * cell:right - cell_x * cell]
        return out

    def _blend(self, x0: int, y0: int, side_px: int) -> UInt8Array:
        """The mosaic's ``side_px`` square from whole mosaic pixel (x0, y0), its tiles blended."""
        import cv2

        x1, y1 = x0 + side_px, y0 + side_px
        accum: Float32Array = np.zeros((side_px, side_px, 3), np.float32)
        weights: Float32Array = np.zeros((side_px, side_px), np.float32)

        # Larger centre distance is processed first only for stable ordering; edge
        # feathering determines the actual blend in overlapping regions.
        ordered = sorted(self._candidate_tiles(x0, y0, x1, y1), key=lambda tile:
                         (float(tile["east"]) - (self._west_m + (x0 + x1) / 2 * self._mpp)) ** 2 +
                         (float(tile["south"]) - (self._north_m + (y0 + y1) / 2 * self._mpp)) ** 2,
                         reverse=True)
        for tile in ordered:
            tile_cx = (float(tile["east"]) - self._west_m) / self._mpp
            tile_cy = (float(tile["south"]) - self._north_m) / self._mpp
            half_x = float(tile["covered_m"]) / (2.0 * self._mpp)
            half_y = half_x
            tx0, ty0, tx1, ty1 = tile_cx - half_x, tile_cy - half_y, tile_cx + half_x, tile_cy + half_y
            ox0, oy0 = max(x0, tx0), max(y0, ty0)
            ox1, oy1 = min(x1, tx1), min(y1, ty1)
            if ox1 <= ox0 or oy1 <= oy0:
                continue
            dx0, dy0 = max(0, math.floor(ox0 - x0)), max(0, math.floor(oy0 - y0))
            dx1, dy1 = min(side_px, math.ceil(ox1 - x0)), min(side_px, math.ceil(oy1 - y0))
            if dx1 <= dx0 or dy1 <= dy0:
                continue
            gx = x0 + np.arange(dx0, dx1, dtype=np.float32) + 0.5
            gy = y0 + np.arange(dy0, dy1, dtype=np.float32) + 0.5
            grid_x, grid_y = np.meshgrid(gx, gy)
            source_x = ((grid_x - tile_cx) * self._mpp / float(tile["mpp_x"])
                        + float(tile["width"]) / 2.0).astype(np.float32)
            source_y = ((grid_y - tile_cy) * self._mpp / float(tile["mpp_y"])
                        + float(tile["height"]) / 2.0).astype(np.float32)
            image = self._tile_rgb(tile)
            sampled = cv2.remap(image, source_x, source_y, cv2.INTER_LINEAR,
                                borderMode=cv2.BORDER_REPLICATE).astype(np.float32)
            edge = np.minimum.reduce((source_x, source_y,
                                      float(tile["width"]) - 1.0 - source_x,
                                      float(tile["height"]) - 1.0 - source_y))
            # The +1 keeps every valid pixel's vote non-zero; only the outer feather
            # band fades, so overlapping tiles blend instead of showing a seam.
            feather = max(TILE_FEATHER_MIN_PX,
                          min(float(tile["width"]), float(tile["height"]))
                          * TILE_FEATHER_FRACTION_OF_TILE)
            weight = np.clip((edge + 1.0) / feather, 0.0, 1.0)
            region = accum[dy0:dy1, dx0:dx1]
            region_weight = weights[dy0:dy1, dx0:dx1]
            region += sampled * weight[..., None]
            region_weight += weight

        valid = weights > 1e-8
        out = np.zeros_like(accum, dtype=np.uint8)
        out[valid] = np.clip(accum[valid] / weights[valid][:, None], 0, 255).astype(np.uint8)
        return out


@dataclass(frozen=True)
class _AircraftOnTheMosaic:
    """The mosaic pixel under the aircraft and the ground one mosaic pixel covers to the east
    and to the south: what places ground a distance from the aircraft on the mosaic."""

    x: float
    y: float
    m_per_px_east: float
    m_per_px_south: float

    def mosaic_places(self, east_m: FloatArray, north_m: FloatArray) -> tuple[FloatArray, FloatArray]:
        return self.x + east_m / self.m_per_px_east, self.y - north_m / self.m_per_px_south


@dataclass(frozen=True)
class _RaysFromAPose:
    """Rays through the picture as a pose points them: their north, east and down parts, and
    which of them look down at the ground rather than toward the horizon or the sky."""

    north: FloatArray
    east: FloatArray
    down: FloatArray
    look_down: BoolArray

    @classmethod
    def pointed_by(cls, camera_to_ned: FloatArray, camera_rays: FloatArray) -> _RaysFromAPose:
        rays = np.einsum("ij,jhw->ihw", camera_to_ned, camera_rays)
        return cls(rays[0], rays[1], rays[2],
                   rays[2] > math.sin(math.radians(HORIZON_MARGIN_DEG)))

    def ground_offsets_m(self, drop_m: float | FloatArray) -> tuple[FloatArray, FloatArray]:
        """How far east and north of the camera each ray is once it is ``drop_m`` below it;
        no distance for a ray that does not look down. Several drops at once, shaped to run
        ahead of the rays' own axes, give the offsets at each of them."""
        down, look_down = np.broadcast_arrays(self.down, self.look_down)
        reach = np.divide(drop_m, self.down,
                          out=np.zeros(np.broadcast_shapes(np.shape(drop_m), down.shape)),
                          where=look_down)
        return self.east * reach, self.north * reach


@dataclass(frozen=True)
class _TerrainUnderAWindow:
    """The terrain's elevations on a grid over a window of the mosaic: the first node stands
    on mosaic pixel (x0, y0) and the nodes ``cell_px`` mosaic pixels apart; NaN where the
    terrain knows none. The nodes stand on the same mosaic pixels whichever window they are
    cut for, so ground two windows share has one terrain. ``highest_m`` and ``lowest_m`` are
    the heights the grid spans."""

    elevations_m: Float32Array
    x0: float
    y0: float
    cell_px: float
    highest_m: float
    lowest_m: float

    def is_level(self) -> bool:
        return self.highest_m - self.lowest_m < TERRAIN_IS_LEVEL_WITHIN_M

    def elevations_m_at(self, mosaic_x: FloatArray, mosaic_y: FloatArray) -> FloatArray:
        """The elevation at mosaic pixels, in the shape they come in, blended between the
        grid's nodes and held at its edge; NaN where the terrain knows none."""
        import cv2

        rows_of_pixels = (-1, mosaic_x.shape[-1])
        return np.asarray(cv2.remap(
            self.elevations_m,
            ((mosaic_x - self.x0) / self.cell_px).astype(np.float32).reshape(rows_of_pixels),
            ((mosaic_y - self.y0) / self.cell_px).astype(np.float32).reshape(rows_of_pixels),
            interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE),
            dtype=np.float64).reshape(mosaic_x.shape)

    def elevation_m_under(self, aircraft: _AircraftOnTheMosaic) -> float:
        return float(self.elevations_m_at(
            np.array([[aircraft.x]], np.float64), np.array([[aircraft.y]], np.float64))[0, 0])

    def drops_to_where_rays_meet_it_m(
        self,
        rays: _RaysFromAPose,
        aircraft: _AircraftOnTheMosaic,
        camera_m: float,
        where_unknown_m: float,
    ) -> FloatArray:
        """How far below a camera ``camera_m`` above sea level each ray first meets the
        terrain, which is ``where_unknown_m`` high where it knows no elevation. Each ray is
        followed down from the highest ground the grid holds to the lowest, and its meeting
        placed between the two steps that bracket it."""
        drops_m = np.linspace(
            camera_m - self.highest_m, camera_m - self.lowest_m, RELIEF_MARCH_STEPS,
            dtype=np.float64)
        east_m, north_m = rays.ground_offsets_m(drops_m[:, None, None])
        ground_m = self.elevations_m_at(*aircraft.mosaic_places(east_m, north_m))
        clearance_m: FloatArray = (camera_m - drops_m[:, None, None]) - np.where(
            np.isfinite(ground_m), ground_m, where_unknown_m)
        met: BoolArray = clearance_m <= 0.0
        first_step_met: IntArray = np.argmax(met, axis=0)
        step_before: IntArray = np.maximum(first_step_met - 1, 0)
        clearance_before_m = np.take_along_axis(clearance_m, step_before[None], axis=0)[0]
        fallen_m = clearance_before_m - np.take_along_axis(
            clearance_m, first_step_met[None], axis=0)[0]
        between_the_steps_m = drops_m[step_before] + (
            drops_m[first_step_met] - drops_m[step_before]) * np.divide(
                clearance_before_m, fallen_m, out=np.zeros_like(fallen_m),
                where=first_step_met > 0)
        return np.where(
            met.any(axis=0), between_the_steps_m, float(drops_m[-1]))


@dataclass(frozen=True)
class _GroundWindow:
    """A square of the mosaic with its unmapped ground guessed, the mosaic pixel its corner
    sits on, and the terrain under it; a world without terrain, or one that knows none here,
    has none. ``far_ground_colour`` is the colour its imagery averages to: what ground too
    far to draw is taken to look like."""

    pixels: UInt8Array
    x0: int
    y0: int
    terrain: _TerrainUnderAWindow | None = None
    far_ground_colour: tuple[float, float, float] = (0.0, 0.0, 0.0)

    @property
    def side_px(self) -> int:
        return int(self.pixels.shape[0])

    def holds(self, x0: int, y0: int, side_px: int) -> bool:
        return (self.x0 <= x0 and self.y0 <= y0
                and x0 + side_px <= self.x0 + self.side_px
                and y0 + side_px <= self.y0 + self.side_px)

    def spare_around_px(self, cx: float, cy: float, side_px: int) -> float:
        """How far the ``side_px`` square centred on (cx, cy) stays inside on its nearest
        side; negative once it reaches out."""
        return min(cx - side_px / 2.0 - self.x0, cy - side_px / 2.0 - self.y0,
                   self.x0 + self.side_px - (cx + side_px / 2.0),
                   self.y0 + self.side_px - (cy + side_px / 2.0))


@dataclass(frozen=True)
class _PixelsOnTheMosaic:
    """Where on the mosaic the ground each pixel of the picture sees lies, how far from the
    aircraft that is, and which pixels see ground at all rather than the sky or ground too
    far to draw."""

    x: FloatArray
    y: FloatArray
    range_m: FloatArray
    see_ground: BoolArray

    def square_side_px(self, aircraft: _AircraftOnTheMosaic) -> int:
        """The side of the square around the aircraft's mosaic pixel that holds every pixel's
        ground, with the border a remap reads past it."""
        farthest_px = max(
            float(np.max(np.abs(self.x[self.see_ground] - aircraft.x))),
            float(np.max(np.abs(self.y[self.see_ground] - aircraft.y)))
        ) if self.see_ground.any() else 1.0
        return max(SMALLEST_WINDOW_SIDE_PX,
                   math.ceil(2.0 * farthest_px) + REMAP_BORDER_PX)


def _average_colour_of_the_imagery(pixels: UInt8Array) -> tuple[float, float, float]:
    """The colour the window's imagery averages to, leaving out the black where the mosaic
    has no imagery; black for a window with none at all."""
    some: UInt8Array = pixels[::AVERAGE_COLOUR_TAKEN_EVERY_PX, ::AVERAGE_COLOUR_TAKEN_EVERY_PX]
    with_imagery = some[some.max(axis=2) > 0]
    if with_imagery.size == 0:
        return (0.0, 0.0, 0.0)
    red, green, blue = with_imagery.mean(axis=0).tolist()
    return (float(red), float(green), float(blue))


class SyntheticPinholeCamera:
    """A pinhole camera over the imagery: ``out_px`` pixels across ``hfov_deg``, and as many
    rows unless ``out_height_px`` gives fewer, which are the middle rows of the square picture
    and the only ones drawn. A frame is made in three stages: the ground view, the scene light
    that reaches the camera through the air, and the camera's sensor. Over ``terrain`` the
    ground view has the terrain's relief: ground higher or lower than the ground under the
    aircraft is seen where its height puts it. Without it the ground is a level plane."""

    def __init__(self, reader: SatReader, hfov_deg: float, out_px: int = 1024,
                 blur_px: float = SENSOR_S_OWN_BLUR_PX,
                 exposure_jitter: float = SENSOR_S_OWN_EXPOSURE_JITTER,
                 noise_std: float = SENSOR_S_OWN_NOISE_STD, seed: int = 0,
                 tilt_down_from_horizontal_deg: float = 90.0,
                 tilt_azimuth_body_deg: float = 0.0,
                 roll_about_boresight_deg: float = 0.0,
                 out_height_px: int | None = None,
                 terrain: Terrain | None = None,
                 never_waits_for_sharper_ground: bool = False) -> None:
        self.reader = reader
        self.terrain = terrain
        self.hfov_deg = float(hfov_deg)
        self.out_px = int(out_px)
        self.tilt_down_from_horizontal_deg = float(tilt_down_from_horizontal_deg)
        self.tilt_azimuth_body_deg = float(tilt_azimuth_body_deg)
        self.roll_about_boresight_deg = float(roll_about_boresight_deg)
        self.out_width = self.out_px
        self.out_height = self.out_px if out_height_px is None else int(out_height_px)
        if not 0 < self.out_height <= self.out_px:
            raise ValueError("the picture's rows are the middle rows of its square: "
                             f"{self.out_height} of {self.out_px}")
        self._rows_left_out_above = (self.out_px - self.out_height) // 2
        rng = np.random.default_rng(seed)
        self._scene_light = SceneLight(self.out_width, self.out_height, self.out_px, rng)
        self.blur_px = float(blur_px)
        self.noise_std = float(noise_std)
        self.exposure_jitter = float(exposure_jitter)
        self._sensor = CameraSensor(self.blur_px, self.exposure_jitter, self.noise_std, rng)
        self._camera_rays: FloatArray | None = None
        self._camera_rays_relief_is_solved_for: FloatArray | None = None
        self._ground_window: _GroundWindow | None = None
        self._next_window: Future[_GroundWindow] | None = None
        self._window_cutter = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="ground-window")
        self._sharper_ground = tuple(
            SharperGround(sharper, reader, self._window_cutter, never_waits_for_sharper_ground)
            for sharper in reader.sharper_levels())

    def footprint_m(self, agl_m: float) -> float:
        return 2.0 * agl_m * math.tan(math.radians(self.hfov_deg / 2.0))

    def frame(self, pose: AircraftPose,
              conditions: FrameConditions | None = None) -> UInt8Array:
        """Render the (out_height, out_px, 3) uint8 RGB camera frame at the given true pose,
        under ``conditions``: clear air and the sensor's own settings where it names none."""
        if pose.agl_m <= 0:
            return np.zeros((self.out_height, self.out_width, 3), np.uint8)
        conditions = conditions or {}
        ground = self._ground_view(
            pose, drawn_along_rays="visibility_km" in conditions or any(
                sharper.is_seen_from(pose.agl_m) for sharper in self._sharper_ground))
        seen = self._scene_light.through_the_air(ground, pose.agl_m, conditions)
        return self._sensor.exposed(seen, conditions)

    def _ground_view(self, pose: AircraftPose, drawn_along_rays: bool = False) -> GroundView:
        """The ground the pose looks at. A level camera looking straight down at level ground
        is drawn without following its rays, unless the air or sharper ground is to be drawn
        along them."""
        if (self.terrain is None and not drawn_along_rays
                and self._looks_straight_down_from_level_flight(pose)):
            square = self._nadir_frame(
                pose.latitude_deg, pose.longitude_deg, self.footprint_m(pose.agl_m),
                *self.reader.m_per_px(), pose.yaw_deg + self.tilt_azimuth_body_deg)
            return GroundView(
                square[self._rows_left_out_above:self._rows_left_out_above + self.out_height])
        return self._ground_where_the_rays_meet_it(pose)

    def _looks_straight_down_from_level_flight(self, pose: AircraftPose) -> bool:
        return (abs(self.tilt_down_from_horizontal_deg - STRAIGHT_DOWN_DEG)
                <= ANGLE_IS_ZERO_WITHIN_DEG
                and abs(self.roll_about_boresight_deg) <= ANGLE_IS_ZERO_WITHIN_DEG
                and abs(pose.roll_deg) <= ANGLE_IS_ZERO_WITHIN_DEG
                and abs(pose.pitch_deg) <= ANGLE_IS_ZERO_WITHIN_DEG)

    def _ground_where_the_rays_meet_it(self, pose: AircraftPose) -> GroundView:
        """The imagery where the ray through each pixel meets the ground: the level ground
        under the aircraft, or the terrain's relief where the world has terrain. Pixels whose
        ray meets no drawn ground are left black, for the scene light to fill in."""
        import cv2

        aircraft = self._aircraft_on_the_mosaic(pose)
        camera_to_ned = self._camera_to_ned(pose)
        rays = _RaysFromAPose.pointed_by(camera_to_ned, self._rays_through_the_pixels())
        if self.terrain is None:
            seen = self._pixels_on_the_mosaic(rays, aircraft, pose.agl_m, pose.agl_m)
            window = self._window_holding(seen, aircraft, pose.agl_m)
        else:
            seen, window = self._pixels_on_the_mosaic_over_terrain(
                pose, camera_to_ned, rays, aircraft)
        map_x = (seen.x - window.x0).astype(np.float32)
        map_y = (seen.y - window.y0).astype(np.float32)
        map_x[~seen.see_ground] = OUTSIDE_THE_WINDOW_PX
        map_y[~seen.see_ground] = OUTSIDE_THE_WINDOW_PX
        picture = cast(UInt8Array, cv2.remap(
            window.pixels, map_x, map_y, interpolation=cv2.INTER_LINEAR,
            borderMode=cv2.BORDER_CONSTANT))
        for sharper in self._sharper_ground:
            picture = sharper.drawn_over(
                picture, seen.x, seen.y, seen.see_ground, aircraft.x, aircraft.y, pose.agl_m)
        return GroundView(
            picture,
            self._beyond_the_drawn_ground(seen, rays, window, pose.agl_m),
            RaysOfAView(rays.north, rays.east, rays.down))

    @staticmethod
    def _beyond_the_drawn_ground(seen: _PixelsOnTheMosaic, rays: _RaysFromAPose,
                                 window: _GroundWindow,
                                 agl_m: float) -> BeyondTheDrawnGround | None:
        """What the picture sees past its near ground; None for a picture of near ground
        alone, which is every picture of a camera looking down from a gentle bank."""
        if (bool(seen.see_ground.all())
                and float(seen.range_m.max()) <= IMAGERY_FADES_FROM_AGL * agl_m):
            return None
        return BeyondTheDrawnGround(
            seen.see_ground, seen.range_m / agl_m,
            rays.down / np.sqrt(rays.north**2 + rays.east**2 + rays.down**2),
            window.far_ground_colour)

    def _pixels_on_the_mosaic_over_terrain(
        self,
        pose: AircraftPose,
        camera_to_ned: FloatArray,
        rays: _RaysFromAPose,
        aircraft: _AircraftOnTheMosaic,
    ) -> tuple[_PixelsOnTheMosaic, _GroundWindow]:
        """Where the rays meet the terrain, and the window that holds that ground. The window
        is asked for by where the few rays relief is solved for would meet level ground, which
        is nearly all the picture sees, so every pixel's ground is worked out only once, with
        the relief; a window that turns out not to hold it all is asked for again."""
        solved_for = _RaysFromAPose.pointed_by(camera_to_ned, self._rays_relief_is_solved_for())
        window = self._window_holding(
            self._pixels_on_the_mosaic(solved_for, aircraft, pose.agl_m, pose.agl_m),
            aircraft, pose.agl_m)
        heights_m = self._heights_above_the_ground_the_rays_meet(
            pose, solved_for, aircraft, window.terrain)
        seen = self._pixels_on_the_mosaic(
            rays, aircraft, pose.agl_m if heights_m is None else heights_m, pose.agl_m)
        side_px = seen.square_side_px(aircraft)
        if not window.holds(round(aircraft.x - side_px / 2.0),
                            round(aircraft.y - side_px / 2.0), side_px):
            window = self._window_holding(seen, aircraft, pose.agl_m)
        return seen, window

    def _aircraft_on_the_mosaic(self, pose: AircraftPose) -> _AircraftOnTheMosaic:
        return _AircraftOnTheMosaic(
            *self.reader.lonlat_to_pixel(pose.longitude_deg, pose.latitude_deg),
            *self.reader.m_per_px())

    def _camera_to_ned(self, pose: AircraftPose) -> FloatArray:
        return camera_to_ned(
            CameraMount(self.hfov_deg, self.tilt_down_from_horizontal_deg,
                        self.tilt_azimuth_body_deg, self.roll_about_boresight_deg),
            pose.yaw_deg, pose.roll_deg, pose.pitch_deg)

    @staticmethod
    def _pixels_on_the_mosaic(
        rays: _RaysFromAPose,
        aircraft: _AircraftOnTheMosaic,
        height_above_the_ground_m: float | FloatArray,
        agl_m: float,
    ) -> _PixelsOnTheMosaic:
        """Where the rays meet ground ``height_above_the_ground_m`` below a camera ``agl_m``
        above the ground under the aircraft."""
        east_m, north_m = rays.ground_offsets_m(height_above_the_ground_m)
        # Near-horizon ground intersections run to infinity. Those pixels are really
        # sky and haze, and asking OpenCV for a planet-sized satellite crop can exceed
        # remap's 16-bit image-size limit.
        range_m: FloatArray = np.hypot(east_m, north_m)
        see_ground = rays.look_down & (range_m <= GROUND_DRAWN_OUT_TO_AGL * agl_m)
        return _PixelsOnTheMosaic(*aircraft.mosaic_places(east_m, north_m), range_m, see_ground)

    def _window_holding(self, seen: _PixelsOnTheMosaic, aircraft: _AircraftOnTheMosaic,
                        agl_m: float) -> _GroundWindow:
        return self._window_around(
            aircraft.x, aircraft.y, seen.square_side_px(aircraft), agl_m,
            min(aircraft.m_per_px_east, aircraft.m_per_px_south))

    def _heights_above_the_ground_the_rays_meet(
        self,
        pose: AircraftPose,
        solved_for: _RaysFromAPose,
        aircraft: _AircraftOnTheMosaic,
        terrain: _TerrainUnderAWindow | None,
    ) -> FloatArray | None:
        """How high above the ground its ray meets the camera stands, for every pixel, worked
        out for the rays ``solved_for`` and blended between them; None where that is the
        aircraft's own height above ground for all of them: over level ground, and where the
        window has no terrain."""
        import cv2

        if terrain is None or terrain.is_level():
            return None
        under_the_aircraft_m = terrain.elevation_m_under(aircraft)
        if not math.isfinite(under_the_aircraft_m):
            return None
        drops_m = terrain.drops_to_where_rays_meet_it_m(
            solved_for, aircraft, under_the_aircraft_m + pose.agl_m, under_the_aircraft_m)
        farther_than_over_level_ground_m = np.where(
            solved_for.look_down, drops_m - pose.agl_m, 0.0).astype(np.float32)
        return pose.agl_m + np.asarray(cv2.resize(
            farther_than_over_level_ground_m, (self.out_width, self.out_height),
            interpolation=cv2.INTER_LINEAR), dtype=np.float64)

    def _rays_through_the_pixels(self) -> FloatArray:
        """The ray through every pixel in camera axes, the same for every frame."""
        if self._camera_rays is None:
            yy, xx = np.mgrid[:self.out_height, :self.out_width]
            self._camera_rays = self._rays_through_pixels_at(xx, yy)
        return self._camera_rays

    def _rays_relief_is_solved_for(self) -> FloatArray:
        """The rays through the middles of the picture's blocks of ``RELIEF_SOLVED_EVERY_PX``
        pixels, placed where a picture of that many blocks is stretched over the whole one."""
        if self._camera_rays_relief_is_solved_for is None:
            across = math.ceil(self.out_width / RELIEF_SOLVED_EVERY_PX)
            down = math.ceil(self.out_height / RELIEF_SOLVED_EVERY_PX)
            xs = (np.arange(across) + PIXEL_CENTRE) * (self.out_width / across) - PIXEL_CENTRE
            ys = (np.arange(down) + PIXEL_CENTRE) * (self.out_height / down) - PIXEL_CENTRE
            across_and_down = np.meshgrid(xs, ys)
            xx: FloatArray = np.asarray(across_and_down[0], dtype=np.float64)
            yy: FloatArray = np.asarray(across_and_down[1], dtype=np.float64)
            self._camera_rays_relief_is_solved_for = self._rays_through_pixels_at(xx, yy)
        return self._camera_rays_relief_is_solved_for

    def _rays_through_pixels_at(self, xx: FloatArray | IntArray,
                                yy: FloatArray | IntArray) -> FloatArray:
        """The rays, in camera axes, through the picture at pixels ``xx`` across and ``yy``
        down, which need not be whole pixels."""
        cx_sensor = (self.out_width - 1.0) / 2.0
        cy_sensor = (self.out_px - 1.0) / 2.0 - self._rows_left_out_above
        f = (self.out_width / 2.0) / math.tan(math.radians(self.hfov_deg / 2.0))
        return np.stack(((xx - cx_sensor) / f, (yy - cy_sensor) / f,
                         np.ones_like(xx)), axis=0).astype(np.float64)

    def _window_around(self, cx: float, cy: float, side_px: int, agl_m: float,
                       m_per_px: float) -> _GroundWindow:
        """The mosaic window holding the ``side_px`` square around (cx, cy): the one already
        cut while it holds it, with the next one cut ahead as the aircraft flies on, sized for
        the flight. The one a frame has to wait for is sized for the flight too, unless the
        aircraft is still within the climb-out, where the frame waits only for a window sized
        for that and the flight's is cut behind it."""
        flight_view_px = self._steepest_view_side_px(
            max(agl_m, self.reader.highest_prepared_agl_m), m_per_px)
        needed_x0, needed_y0 = round(cx - side_px / 2.0), round(cy - side_px / 2.0)
        window = self._take_the_next_window_once_cut()
        if window is not None and window.holds(needed_x0, needed_y0, side_px):
            spare_px = flight_view_px * WINDOW_SPARE_SHARE_OF_THE_STEEPEST_VIEW / 2.0
            spare_left_px = window.spare_around_px(cx, cy, flight_view_px)
            if (self._next_window is None
                    and spare_left_px < spare_px * (1.0 - NEXT_WINDOW_CUT_AT_SPARE_SHARE_USED)):
                self._next_window = self._window_cutter.submit(
                    self._cut_window, cx, cy, flight_view_px)
            return window
        if self._next_window is not None:
            window = self._next_window.result()
            self._next_window = None
            self._ground_window = window
            if window.holds(needed_x0, needed_y0, side_px):
                return window
        self._ground_window = self._cut_window(
            cx, cy,
            flight_view_px if agl_m > LOWEST_AGL_A_WINDOW_IS_SIZED_FOR_M
            else self._steepest_view_side_px(agl_m, m_per_px))
        return self._ground_window

    def _take_the_next_window_once_cut(self) -> _GroundWindow | None:
        if self._next_window is not None and self._next_window.done():
            self._ground_window = self._next_window.result()
            self._next_window = None
        return self._ground_window

    @staticmethod
    def _steepest_view_side_px(agl_m: float, m_per_px: float) -> int:
        sized_for_agl_m = max(agl_m, LOWEST_AGL_A_WINDOW_IS_SIZED_FOR_M)
        return int(math.ceil(2.0 * GROUND_DRAWN_OUT_TO_AGL * sized_for_agl_m / m_per_px)
                   + REMAP_BORDER_PX)

    def _cut_window(self, cx: float, cy: float, steepest_view_px: int) -> _GroundWindow:
        side_px = math.ceil(
            steepest_view_px * (1.0 + WINDOW_SPARE_SHARE_OF_THE_STEEPEST_VIEW))
        x0, y0 = round(cx - side_px / 2.0), round(cy - side_px / 2.0)
        pixels = self.reader.crop_satellite(cx, cy, side_px)
        return _GroundWindow(
            with_unmapped_ground_guessed(pixels), x0, y0,
            self._terrain_under(x0, y0, side_px), _average_colour_of_the_imagery(pixels))

    def _terrain_under(self, x0: int, y0: int, side_px: int) -> _TerrainUnderAWindow | None:
        """The terrain under the square of the mosaic whose corner sits on pixel (x0, y0);
        None where the world has no terrain or knows none here."""
        if self.terrain is None:
            return None
        cell_px = TERRAIN_CELL_M / min(self.reader.m_per_px())
        first_across, first_down = math.floor(x0 / cell_px), math.floor(y0 / cell_px)
        nodes_across_px = np.arange(
            first_across, math.ceil((x0 + side_px) / cell_px) + 1) * cell_px
        nodes_down_px = np.arange(first_down, math.ceil((y0 + side_px) / cell_px) + 1) * cell_px
        nodes = np.meshgrid(nodes_across_px, nodes_down_px)
        longitudes_deg, latitudes_deg = self.reader.pixel_to_lonlat(
            np.asarray(nodes[0], dtype=np.float64), np.asarray(nodes[1], dtype=np.float64))
        elevations_m = self.terrain.elevations_m_at(
            latitudes_deg, longitudes_deg).astype(np.float32)
        if not np.isfinite(elevations_m).any():
            return None
        return _TerrainUnderAWindow(
            elevations_m, first_across * cell_px, first_down * cell_px, cell_px,
            highest_m=float(np.nanmax(elevations_m)), lowest_m=float(np.nanmin(elevations_m)))

    def _nadir_frame(self, lat: float, lon: float, fp: float,
                     m_x: float, m_y: float, yaw_deg: float) -> UInt8Array:
        """Fast crop/rotate path for a level nadir camera."""
        import cv2

        # Imagery ground sample distance can be non-square (Web Mercator tiles away from the
        # equator are). A square PIXEL window renders anisotropically stretched ground, and
        # optical flow then over- or under-measures motion by m_y/m_x depending on
        # heading — a speed bias large enough to trip the arbiter's velocity channel.
        # Read a square-METRE window and resample to an isotropic working GSD first.
        isotropic_gsd_m_px = max(m_x, m_y)
        rotation_safe_side_m = fp * math.sqrt(2.0) + 4 * isotropic_gsd_m_px
        source_window_px = math.ceil(rotation_safe_side_m / min(m_x, m_y)) + 2
        cx, cy = self.reader.lonlat_to_pixel(lon, lat)
        raw = with_unmapped_ground_guessed(
            self.reader.crop_satellite(cx, cy, source_window_px))
        # The crop starts at the whole imagery pixel nearest its corner; the part of a pixel
        # that leaves out is put back below, or the ground would move in whole-pixel steps.
        left_out_x = (cx - source_window_px / 2.0) - round(cx - source_window_px / 2.0)
        left_out_y = (cy - source_window_px / 2.0) - round(cy - source_window_px / 2.0)
        iso_w = round(source_window_px * m_x / isotropic_gsd_m_px)
        iso_h = round(source_window_px * m_y / isotropic_gsd_m_px)
        img = cast(UInt8Array, cv2.resize(raw, (iso_w, iso_h), interpolation=cv2.INTER_AREA))

        big = int(rotation_safe_side_m / isotropic_gsd_m_px)
        y0, x0 = (iso_h - big) // 2, (iso_w - big) // 2
        img = img[max(0, y0) : y0 + big, max(0, x0) : x0 + big]
        # cv2 treats a positive rotation angle as counter-clockwise, which turns the
        # north-up crop into the camera view.
        m = cv2.getRotationMatrix2D((img.shape[1] / 2, img.shape[0] / 2), float(yaw_deg), 1.0)
        put_back = np.array([-left_out_x * iso_w / source_window_px,
                             -left_out_y * iso_h / source_window_px])
        m[:, 2] += m[:, :2] @ put_back
        img = cast(UInt8Array, cv2.warpAffine(img, m, (img.shape[1], img.shape[0]), flags=cv2.INTER_LINEAR))
        footprint_px = max(1, round(fp / isotropic_gsd_m_px))
        ky, kx = (img.shape[0] - footprint_px) // 2, (img.shape[1] - footprint_px) // 2
        img = img[ky : ky + footprint_px, kx : kx + footprint_px]
        return cast(UInt8Array, cv2.resize(
            img, (self.out_px, self.out_px), interpolation=cv2.INTER_AREA))
