"""Drawing a world: the camera its settings describe, over its imagery and terrain, drawing
every frame under the world's look."""
from __future__ import annotations

import math
from pathlib import Path
from typing import cast

import cv2
import numpy as np
import pytest

from virtual_uav_camera.__main__ import main
from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.drawing import camera_over, fov_across_the_frame_width_deg
from virtual_uav_camera.pose import Pose
from virtual_uav_camera.settings import WorldSettings
from virtual_uav_camera.terrain_tiles import TerrainTiles

from .a_pretend_web import PretendWeb
from .a_small_route import a_small_world

OVER_THE_ROUTE = (50.78, 30.12)
AGL_M = 400.0
SMALL_FRAME = {"width_px": 160, "height_px": 90}
NOON = "2026-07-10T10:00:00+00:00"
DUSK = "2026-07-10T19:15:00+00:00"
STEADY = {"noise_std": 0.0, "exposure_jitter": 0.0}


def _world(tmp_path: Path, **changed: object) -> Path:
    return a_small_world(tmp_path, PretendWeb(), **(
        {"camera": {"field_of_view_deg": 80, **SMALL_FRAME}, "sensor": STEADY} | changed))


def _frame(world: Path) -> UInt8Array:
    return camera_over(world).frame(Pose(*OVER_THE_ROUTE, AGL_M))


def test_the_field_of_view_spans_the_shorter_side_of_the_frame() -> None:
    assert fov_across_the_frame_width_deg(58.0, 640, 640) == pytest.approx(58.0)
    assert fov_across_the_frame_width_deg(58.0, 1280, 720) == pytest.approx(
        math.degrees(2.0 * math.atan(math.tan(math.radians(29.0)) * 1280 / 720)))
    assert fov_across_the_frame_width_deg(58.0, 720, 1280) == pytest.approx(58.0)


def test_the_camera_over_a_world_draws_its_imagery_over_its_terrain_at_its_frame_size(
        tmp_path: Path) -> None:
    world = _world(tmp_path)

    camera = camera_over(world)
    frame = camera.frame(Pose(*OVER_THE_ROUTE, AGL_M))

    assert isinstance(camera.terrain, TerrainTiles)
    assert frame.shape == (SMALL_FRAME["height_px"], SMALL_FRAME["width_px"], 3)
    assert int(frame.max(axis=2).min()) > 0, "no pixel of the frame is unmapped"


def test_a_world_s_sensor_blur_blurs_every_frame(tmp_path: Path) -> None:
    sharp = _frame(_world(tmp_path / "sharp"))
    blurred = _frame(_world(tmp_path / "blurred", sensor=STEADY | {"blur_px": 3.0}))

    assert float(np.abs(np.diff(blurred.astype(float), axis=1)).mean()) < float(
        np.abs(np.diff(sharp.astype(float), axis=1)).mean())


def test_a_world_lit_at_dusk_is_darker_than_one_lit_at_noon(tmp_path: Path) -> None:
    noon = _frame(_world(tmp_path / "noon", time=NOON))
    dusk = _frame(_world(tmp_path / "dusk", time=DUSK))

    assert float(dusk.mean()) < 0.5 * float(noon.mean())


def test_a_world_in_fog_is_greyer_than_one_in_clear_air(tmp_path: Path) -> None:
    clear = _frame(_world(tmp_path / "clear"))
    foggy = _frame(_world(tmp_path / "foggy", air={"fog": 0.8}))

    assert float(foggy.std()) < float(clear.std())


def test_a_look_tried_on_a_world_draws_what_the_world_created_with_it_draws(
        tmp_path: Path) -> None:
    plain = _world(tmp_path / "plain")
    looked = _world(tmp_path / "looked", time=NOON, air={"fog": 0.3},
                    sensor=STEADY | {"blur_px": 1.5})
    tried = WorldSettings.from_record(
        {"time": NOON, "air": {"fog": 0.3}, "sensor": STEADY | {"blur_px": 1.5}}).look

    assert np.array_equal(
        camera_over(plain, look=tried).frame(Pose(*OVER_THE_ROUTE, AGL_M)), _frame(looked))


def test_the_frame_command_writes_the_picture_the_world_s_camera_draws_at_a_pose(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    world = _world(tmp_path)
    picture = tmp_path / "frame.png"

    status = main([
        "frame", "--world", str(world),
        "--latitude", str(OVER_THE_ROUTE[0]), "--longitude", str(OVER_THE_ROUTE[1]),
        "--agl-m", str(AGL_M), "--yaw-deg", "90", "--roll-deg", "10", "--output", str(picture)])

    assert status == 0
    drawn = cast(UInt8Array, cv2.imread(str(picture), cv2.IMREAD_COLOR))
    assert drawn.shape == (SMALL_FRAME["height_px"], SMALL_FRAME["width_px"], 3)
    assert int(drawn.max(axis=2).min()) > 0
    assert "160 by 90" in capsys.readouterr().out


def test_the_frame_command_says_why_it_could_not_draw(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    status = main([
        "frame", "--world", str(tmp_path / "no-such-world"),
        "--latitude", "50.78", "--longitude", "30.12", "--agl-m", "400",
        "--output", str(tmp_path / "frame.png")])

    assert status == 1
    assert "world.json" in capsys.readouterr().err
    assert not (tmp_path / "frame.png").exists()
