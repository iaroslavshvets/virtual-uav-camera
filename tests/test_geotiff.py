"""A GeoTIFF kept in tiles on the web, read a tile at a time: how Sentinel-2's pictures are
published."""
from __future__ import annotations

from datetime import UTC, datetime

import numpy as np
import pytest

from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.geotiff import TiledGeoTiff
from virtual_uav_camera.utm import UtmZone

from .a_pretend_sentinel import PretendPicture, PretendSentinel, geotiff

EPSG = 32635
WEST_M, NORTH_M = 700_000.0, 5_700_000.0
METRES_A_PIXEL = 10.0
TILE_PX = 64
ZONE = UtmZone.of_epsg(EPSG)


def _a_picture(width_px: int = 200, height_px: int = 150) -> UInt8Array:
    """Every pixel tells its column in red, its row in green and both in blue."""
    rows, columns = np.mgrid[0:height_px, 0:width_px]
    return np.stack([columns, rows, columns + rows], axis=-1).astype(np.uint8)


def _on_the_web(pixels: UInt8Array, **how: int) -> tuple[PretendSentinel, str]:
    stored = geotiff(pixels, west_m=WEST_M, north_m=NORTH_M, metres_a_pixel=METRES_A_PIXEL,
                     epsg=EPSG, tile_px=TILE_PX, **how)
    picture = PretendPicture("a-picture", datetime(2026, 7, 18, tzinfo=UTC), stored, stored)
    return PretendSentinel(picture), picture.true_colour_address


def test_a_window_of_the_picture_is_read_as_it_was_stored() -> None:
    pixels = _a_picture()
    web, address = _on_the_web(pixels)

    window = TiledGeoTiff.on(web, address).window(left_px=50, top_px=40, width_px=90, height_px=70)

    assert np.array_equal(window, pixels[40:110, 50:140])


def test_a_picture_of_one_sample_is_read_too() -> None:
    classes = (np.arange(150 * 200) % 12).astype(np.uint8).reshape(150, 200)
    web, address = _on_the_web(classes)

    window = TiledGeoTiff.on(web, address).window(left_px=60, top_px=60, width_px=10, height_px=5)

    assert np.array_equal(window[..., 0], classes[60:65, 60:70])


def test_only_the_tiles_a_window_lies_on_are_fetched_and_only_once() -> None:
    web, address = _on_the_web(_a_picture())
    picture = TiledGeoTiff.on(web, address)
    header_parts = len(web.parts_asked)

    picture.window(left_px=70, top_px=10, width_px=20, height_px=20)
    picture.window(left_px=80, top_px=20, width_px=30, height_px=30)

    assert len(web.parts_asked) - header_parts == 1


def test_past_its_edge_a_picture_holds_no_data() -> None:
    pixels = _a_picture()
    web, address = _on_the_web(pixels)

    window = TiledGeoTiff.on(web, address).window(left_px=190, top_px=-5, width_px=20, height_px=10)

    assert np.array_equal(window[5:, :10], pixels[:5, 190:])
    assert not window[:5].any()
    assert not window[:, 10:].any()


def test_the_picture_says_where_on_the_earth_it_lies() -> None:
    web, address = _on_the_web(_a_picture())

    picture = TiledGeoTiff.on(web, address)

    assert picture.zone == ZONE
    assert (picture.west_m, picture.north_m, picture.metres_a_pixel) == (
        WEST_M, NORTH_M, METRES_A_PIXEL)
    assert (picture.width_px, picture.height_px) == (200, 150)


def test_a_place_s_pixel_is_the_one_its_ground_lies_in() -> None:
    web, address = _on_the_web(_a_picture())
    picture = TiledGeoTiff.on(web, address)
    eastings_m, northings_m = ZONE.eastings_and_northings_m(np.array([51.4]), np.array([29.9]))

    columns, rows = picture.pixels_of(np.array([51.4]), np.array([29.9]))

    assert columns[0] == pytest.approx((eastings_m[0] - WEST_M) / METRES_A_PIXEL)
    assert rows[0] == pytest.approx((NORTH_M - northings_m[0]) / METRES_A_PIXEL)


def test_a_picture_stored_another_way_is_refused() -> None:
    not_deflated = 5
    web, address = _on_the_web(_a_picture(), compression=not_deflated)

    with pytest.raises(ValueError, match="deflate"):
        TiledGeoTiff.on(web, address)


def test_a_file_that_is_no_tiff_is_refused() -> None:
    picture = PretendPicture("no-tiff", datetime(2026, 7, 18, tzinfo=UTC), b"<html>" * 100, b"")
    web = PretendSentinel(picture)

    with pytest.raises(ValueError, match="TIFF"):
        TiledGeoTiff.on(web, picture.true_colour_address)
