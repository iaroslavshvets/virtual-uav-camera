"""Sharper ground: imagery finer than the mosaic a camera draws from, drawn over the picture
where the aircraft is low enough for its camera to see the difference.

A world holds such imagery where its route is planned low. Each level of it is a mosaic of
its own; a camera at or below the height the level is for draws a window of it over the ground
the picture shows, and the world's own imagery shows through where the level has none.
"""
from __future__ import annotations

import math
from collections.abc import Sequence
from concurrent.futures import Future, ThreadPoolExecutor
from dataclasses import dataclass
from typing import Protocol, cast

import numpy as np

from .arrays import BoolArray, Float32Array, FloatArray, UInt8Array

# A level is drawn over the ground out to this many heights above ground from the aircraft, at
# the greatest height it is for: farther off, a pixel covers more ground than the world's own
# imagery tells apart.
SHARPER_GROUND_DRAWN_OUT_TO_AGL = 2.0
# A window is this much wider than that ground, and another is cut once the aircraft has used
# up half of the spare room on a side.
WINDOW_SPARE_SHARE = 1.0
SPARE_USED_BEFORE_ANOTHER_WINDOW = 0.5
# Where a level's imagery ends it gives way to the world's own over this much ground.
GIVES_WAY_OVER_M = 20.0
OPAQUE = 255
OUTSIDE_THE_WINDOW_PX = -1.0
FAR_APART_PX = 1000.0


class ImageryReader(Protocol):
    """What a camera needs from a mosaic of imagery. ``highest_prepared_agl_m`` is the highest
    height the imagery was prepared to be seen from, 0 for imagery prepared for no flight.
    ``sharper_levels`` are the mosaics of finer imagery of the same ground, the coarsest
    first, each prepared to be seen from the height its imagery is sharp enough for."""

    @property
    def highest_prepared_agl_m(self) -> float: ...
    def lonlat_to_pixel(self, lon: float, lat: float) -> tuple[float, float]: ...
    def pixel_to_lonlat(self, x: FloatArray, y: FloatArray) -> tuple[FloatArray, FloatArray]: ...
    def m_per_px(self) -> tuple[float, float]: ...
    def crop_satellite(self, cx: float, cy: float, side_px: int) -> UInt8Array: ...
    def sharper_levels(self) -> Sequence[ImageryReader]: ...


@dataclass(frozen=True)
class _Window:
    """A square of a sharper mosaic around the aircraft: its colours, and how much of each
    pixel is the sharper imagery's, which falls to nothing toward where that imagery ends and
    toward the window's own edge."""

    colours_and_share: UInt8Array
    x0: int
    y0: int
    spare_px: float
    has_imagery: bool

    @property
    def side_px(self) -> int:
        return int(self.colours_and_share.shape[0])

    def is_still_around(self, x: float, y: float) -> bool:
        middle = self.side_px / 2.0
        used_px = max(abs(x - self.x0 - middle), abs(y - self.y0 - middle))
        return used_px <= self.spare_px * SPARE_USED_BEFORE_ANOTHER_WINDOW


class SharperGround:
    """One level of sharper imagery over the mosaic a camera draws from. A camera that never
    waits has the level's window cut on ``cutter`` and draws without it until it is there."""

    def __init__(self, sharper: ImageryReader, mosaic: ImageryReader, cutter: ThreadPoolExecutor,
                 never_waits: bool) -> None:
        self._sharper = sharper
        self._cutter = cutter
        self._never_waits = never_waits
        self._window: _Window | None = None
        self._being_cut: Future[_Window] | None = None
        self._metres_a_pixel = min(sharper.m_per_px())
        far = np.array([0.0, FAR_APART_PX])
        longitudes_deg, latitudes_deg = mosaic.pixel_to_lonlat(far, far)
        (x_of_the_corner, y_of_the_corner), (x_far, y_far) = (
            sharper.lonlat_to_pixel(float(longitude_deg), float(latitude_deg))
            for longitude_deg, latitude_deg in zip(longitudes_deg, latitudes_deg, strict=False))
        self._across = ((x_far - x_of_the_corner) / FAR_APART_PX, x_of_the_corner)
        self._down = ((y_far - y_of_the_corner) / FAR_APART_PX, y_of_the_corner)

    def is_seen_from(self, agl_m: float) -> bool:
        return agl_m <= self._sharper.highest_prepared_agl_m

    def drawn_over(self, picture: UInt8Array, mosaic_x: FloatArray, mosaic_y: FloatArray,
                   see_ground: BoolArray, aircraft_x: float, aircraft_y: float,
                   agl_m: float) -> UInt8Array:
        """The picture with this level's imagery over the ground it shows. ``mosaic_x`` and
        ``mosaic_y`` say where on the camera's own mosaic each pixel's ground lies, and the
        aircraft's place is given on that mosaic too."""
        import cv2

        if not self.is_seen_from(agl_m):
            return picture
        window = self._window_around(self._on_the_level(aircraft_x, self._across),
                                     self._on_the_level(aircraft_y, self._down))
        if window is None or not window.has_imagery:
            return picture
        window_x = (self._on_the_level(mosaic_x, self._across) - window.x0).astype(np.float32)
        window_y = (self._on_the_level(mosaic_y, self._down) - window.y0).astype(np.float32)
        window_x[~see_ground] = OUTSIDE_THE_WINDOW_PX
        window_y[~see_ground] = OUTSIDE_THE_WINDOW_PX
        seen = cv2.remap(window.colours_and_share, window_x, window_y,
                         interpolation=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        share = seen[..., 3:].astype(np.float32) / OPAQUE
        return np.rint(picture * (1.0 - share) + seen[..., :3] * share).astype(np.uint8)

    @staticmethod
    def _on_the_level(on_the_mosaic: FloatArray | float,
                      scale_and_offset: tuple[float, float]) -> FloatArray:
        scale, offset = scale_and_offset
        return np.asarray(on_the_mosaic, dtype=np.float64) * scale + offset

    def _window_around(self, x: FloatArray, y: FloatArray) -> _Window | None:
        at_x, at_y = float(x), float(y)
        if self._being_cut is not None and self._being_cut.done():
            self._window, self._being_cut = self._being_cut.result(), None
        if self._window is None or not self._window.is_still_around(at_x, at_y):
            if not self._never_waits:
                self._window = self._cut(at_x, at_y)
            elif self._being_cut is None:
                self._being_cut = self._cutter.submit(self._cut, at_x, at_y)
        return self._window

    def _cut(self, x: float, y: float) -> _Window:
        import cv2

        seen_side_px = (2.0 * SHARPER_GROUND_DRAWN_OUT_TO_AGL
                        * self._sharper.highest_prepared_agl_m / self._metres_a_pixel)
        side_px = math.ceil(seen_side_px * (1.0 + WINDOW_SPARE_SHARE))
        colours = self._sharper.crop_satellite(x, y, side_px)
        held = (colours.max(axis=2) > 0).astype(np.uint8)
        held[0, :] = held[-1, :] = held[:, 0] = held[:, -1] = 0
        from_the_end_px = cast(
            Float32Array, cv2.distanceTransform(held, cv2.DIST_L2, cv2.DIST_MASK_3))
        share = np.clip(from_the_end_px * (self._metres_a_pixel / GIVES_WAY_OVER_M), 0.0, 1.0)
        return _Window(
            np.dstack((colours, np.rint(share * OPAQUE).astype(np.uint8))),
            round(x - side_px / 2.0), round(y - side_px / 2.0),
            spare_px=seen_side_px * WINDOW_SPARE_SHARE / 2.0, has_imagery=bool(held.any()))
