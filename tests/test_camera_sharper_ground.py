"""Sharper imagery low down: where a world holds imagery finer than its own, a camera low
enough to see the difference draws it over the picture."""
from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np
import pytest

from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.drawing import camera_over
from virtual_uav_camera.pose import Pose
from virtual_uav_camera.synthetic_camera import ArrayReader, SyntheticPinholeCamera, WorldImagery

from .a_pretend_web import PretendWeb
from .a_small_route import a_small_world

LATITUDE_DEG, LONGITUDE_DEG = 50.75, 30.2
METRES_A_DEGREE_OF_LATITUDE = 111_194.9
COARSE_M_A_PIXEL = 2.0
SHARP_M_A_PIXEL = 0.5
SHARP_SIDE_PX = 2400
SHARP_IS_SEEN_FROM_BELOW_AGL_M = 150.0
LOW_AGL_M = 60.0
HIGH_AGL_M = 400.0
GENTLE_BANK_DEG = 3.0
CAMERA_SIDE_PX = 160
FOV_DEG = 60.0
A_MARK_SIDE_M = 6.0
A_MARK_WEST_M, A_MARK_NORTH_M = 300.0, 120.0
WITHIN_PX = 1.5
SEEN_WITHIN_S = 10.0


def _coarse_ground() -> UInt8Array:
    """Smooth ground with nothing fine in it, as imagery too coarse for a low camera is."""
    rng = np.random.default_rng(3)
    blobs = rng.random((24, 24)).astype(np.float32)
    smooth = np.asarray(cv2.resize(blobs, (1200, 1200), interpolation=cv2.INTER_CUBIC),
                        dtype=np.float32)
    grey = (90 + 60 * (smooth - smooth.min()) / (np.ptp(smooth) + 1e-9)).astype(np.uint8)
    return np.stack([grey, grey, grey], axis=-1)


def _sharp_ground() -> UInt8Array:
    """Metre-wide checks over the western half and no imagery over the eastern, with one
    bright mark north-west of the middle."""
    rows, columns = np.mgrid[0:SHARP_SIDE_PX, 0:SHARP_SIDE_PX]
    checks = (((rows // 2) + (columns // 2)) % 2).astype(np.uint8)
    picture: UInt8Array = np.repeat((80 + 80 * checks)[..., None], 3, axis=2).astype(np.uint8)
    picture[:, SHARP_SIDE_PX // 2:] = 0
    middle = SHARP_SIDE_PX // 2
    half_mark_px = round(A_MARK_SIDE_M / SHARP_M_A_PIXEL / 2.0)
    mark_row = middle - round(A_MARK_NORTH_M / SHARP_M_A_PIXEL)
    mark_column = middle - round(A_MARK_WEST_M / SHARP_M_A_PIXEL)
    picture[mark_row - half_mark_px:mark_row + half_mark_px,
            mark_column - half_mark_px:mark_column + half_mark_px] = (255, 40, 40)
    return picture


def _ground(with_sharper: bool = True,
            seen_from_below_agl_m: float = SHARP_IS_SEEN_FROM_BELOW_AGL_M) -> ArrayReader:
    sharp = ArrayReader(_sharp_ground(), SHARP_M_A_PIXEL, origin_lat=LATITUDE_DEG,
                        origin_lon=LONGITUDE_DEG, highest_prepared_agl_m=seen_from_below_agl_m)
    return ArrayReader(_coarse_ground(), COARSE_M_A_PIXEL, origin_lat=LATITUDE_DEG,
                       origin_lon=LONGITUDE_DEG, sharper=(sharp,) if with_sharper else ())


def _camera(with_sharper: bool = True, *,
            never_waits_for_sharper_ground: bool = False) -> SyntheticPinholeCamera:
    return SyntheticPinholeCamera(
        _ground(with_sharper), hfov_deg=FOV_DEG, out_px=CAMERA_SIDE_PX, blur_px=0.0,
        exposure_jitter=0.0, noise_std=0.0,
        never_waits_for_sharper_ground=never_waits_for_sharper_ground)


def _over(west_m: float, north_m: float, agl_m: float, roll_deg: float = 0.0) -> Pose:
    return Pose(
        LATITUDE_DEG + north_m / METRES_A_DEGREE_OF_LATITUDE,
        LONGITUDE_DEG - west_m / (
            METRES_A_DEGREE_OF_LATITUDE * float(np.cos(np.radians(LATITUDE_DEG)))),
        agl_m, roll_deg=roll_deg)


# A camera in a gentle bank is drawn ray by ray whatever its imagery holds, so two cameras
# that differ only in their sharper imagery draw the world's own alike.
OVER_THE_SHARP_GROUND = _over(200.0, 0.0, LOW_AGL_M, GENTLE_BANK_DEG)
OVER_GROUND_WITH_NO_SHARPER_IMAGERY = _over(-300.0, 0.0, LOW_AGL_M, GENTLE_BANK_DEG)


def _contrast(frame: UInt8Array) -> float:
    return float(frame.astype(np.float64).std())


def test_a_low_camera_sees_the_sharper_imagery() -> None:
    sharp = _camera().frame(OVER_THE_SHARP_GROUND)
    coarse = _camera(with_sharper=False).frame(OVER_THE_SHARP_GROUND)

    assert _contrast(sharp) > 5.0 * _contrast(coarse)


def test_above_the_height_the_sharper_imagery_is_for_a_frame_is_drawn_as_it_was() -> None:
    high = _over(200.0, 0.0, HIGH_AGL_M, GENTLE_BANK_DEG)

    assert np.array_equal(_camera().frame(high), _camera(with_sharper=False).frame(high))


def test_where_there_is_no_sharper_imagery_a_low_frame_is_drawn_from_the_world_s_own() -> None:
    assert np.array_equal(
        _camera().frame(OVER_GROUND_WITH_NO_SHARPER_IMAGERY),
        _camera(with_sharper=False).frame(OVER_GROUND_WITH_NO_SHARPER_IMAGERY))


def test_the_sharper_imagery_lies_where_its_ground_is() -> None:
    frame = _camera().frame(_over(A_MARK_WEST_M, A_MARK_NORTH_M, LOW_AGL_M)).astype(np.float64)

    redder_than_green = frame[..., 0] - frame[..., 1]
    rows, columns = np.nonzero(redder_than_green > 100.0)
    assert rows.size > 0, "the mark is in the picture"
    middle = (CAMERA_SIDE_PX - 1) / 2.0
    assert float(rows.mean()) == pytest.approx(middle, abs=WITHIN_PX)
    assert float(columns.mean()) == pytest.approx(middle, abs=WITHIN_PX)


def test_sharper_imagery_gives_way_to_the_world_s_own_evenly_where_it_ends() -> None:
    frame = _camera().frame(_over(0.0, 0.0, LOW_AGL_M))

    deep_in_the_sharp, at_its_end, past_it = (
        _contrast(frame[:, columns]) for columns in (slice(0, 30), slice(60, 78), slice(110, 160)))
    assert deep_in_the_sharp > at_its_end > past_it


def test_a_camera_that_flies_on_sees_the_sharper_imagery_of_the_ground_it_comes_to() -> None:
    skimming_agl_m = 15.0
    camera = SyntheticPinholeCamera(
        _ground(seen_from_below_agl_m=20.0), hfov_deg=FOV_DEG, out_px=CAMERA_SIDE_PX,
        blur_px=0.0, exposure_jitter=0.0, noise_std=0.0)
    coarse = _camera(with_sharper=False)
    where_it_started = _over(500.0, 0.0, skimming_agl_m, GENTLE_BANK_DEG)
    far_from_there = _over(100.0, 0.0, skimming_agl_m, GENTLE_BANK_DEG)

    camera.frame(where_it_started)
    arrived = camera.frame(far_from_there)

    assert _contrast(arrived) > 5.0 * _contrast(coarse.frame(far_from_there))


def test_a_camera_that_never_waits_draws_the_sharper_imagery_once_it_is_cut() -> None:
    camera = _camera(never_waits_for_sharper_ground=True)
    coarse = _camera(with_sharper=False).frame(OVER_THE_SHARP_GROUND)

    first = camera.frame(OVER_THE_SHARP_GROUND)
    assert np.array_equal(first, coarse), "the first frame is not held up for the cut"
    seen_by = time.monotonic() + SEEN_WITHIN_S
    while time.monotonic() < seen_by:
        if _contrast(camera.frame(OVER_THE_SHARP_GROUND)) > 5.0 * _contrast(coarse):
            return
        time.sleep(0.02)
    pytest.fail("the sharper imagery was never drawn")


def _world(tmp_path: Path, sharpest_zoom: int) -> Path:
    return a_small_world(tmp_path, PretendWeb(sharpest_zoom), sensor={"noise_std": 0.0})


def test_a_world_s_own_imagery_is_read_as_it_was_whatever_sharper_imagery_it_holds(
        tmp_path: Path) -> None:
    plain = _world(tmp_path / "plain", sharpest_zoom=16)
    sharp = _world(tmp_path / "sharp", sharpest_zoom=18)

    as_it_was, with_sharper = WorldImagery(plain), WorldImagery(sharp)

    assert with_sharper.m_per_px() == as_it_was.m_per_px()
    assert with_sharper.highest_prepared_agl_m == as_it_was.highest_prepared_agl_m
    place = as_it_was.lonlat_to_pixel(30.1, 50.78)
    assert with_sharper.lonlat_to_pixel(30.1, 50.78) == pytest.approx(place)
    assert np.array_equal(with_sharper.crop_satellite(*place, 600),
                          as_it_was.crop_satellite(*place, 600))
    assert as_it_was.sharper_levels() == ()


def test_a_world_s_sharper_imagery_is_read_level_by_level_the_coarsest_first(
        tmp_path: Path) -> None:
    sharp = _world(tmp_path, sharpest_zoom=18)
    own = WorldImagery(sharp)

    twice_as_sharp, four_times_as_sharp = own.sharper_levels()

    assert twice_as_sharp.m_per_px()[0] == pytest.approx(own.m_per_px()[0] / 2.0, rel=1e-3)
    assert four_times_as_sharp.m_per_px()[0] == pytest.approx(own.m_per_px()[0] / 4.0, rel=1e-3)
    assert (twice_as_sharp.highest_prepared_agl_m
            == pytest.approx(2.0 * four_times_as_sharp.highest_prepared_agl_m, abs=0.2))
    assert twice_as_sharp.sharper_levels() == ()


def test_the_camera_over_a_world_draws_its_sharper_imagery_from_where_a_frame_is_finer(
        tmp_path: Path) -> None:
    sharp = _world(tmp_path / "sharp", sharpest_zoom=17)
    plain = _world(tmp_path / "plain", sharpest_zoom=16)
    at_cruise = Pose(50.78, 30.1, 400.0)
    from_where_a_row_covers_more_than_an_imagery_pixel = Pose(50.78, 30.1, 500.0)

    def frame(world: Path, pose: Pose) -> UInt8Array:
        return camera_over(world, width_px=160, height_px=120, exposure_jitter=0.0).frame(pose)

    assert not np.array_equal(frame(sharp, at_cruise), frame(plain, at_cruise))
    assert np.array_equal(
        frame(sharp, from_where_a_row_covers_more_than_an_imagery_pixel),
        frame(plain, from_where_a_row_covers_more_than_an_imagery_pixel))
