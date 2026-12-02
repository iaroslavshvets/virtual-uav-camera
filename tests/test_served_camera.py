"""The camera command: a live camera of a world served as a video stream. Poses go in as
lines of JSON in UDP datagrams, and the frames come out as MJPEG over HTTP, which is what a
program that reads a camera can open on any machine."""
from __future__ import annotations

import json
import shutil
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator
from http.client import HTTPResponse
from pathlib import Path
from typing import cast

import cv2
import numpy as np
import pytest

from virtual_uav_camera.__main__ import NOT_DONE, main
from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.interface import ServedInterface
from virtual_uav_camera.pose import POSE_HEADER, pose_on_the_wire
from virtual_uav_camera.served_camera import (
    EXPOSED_HEADER,
    STREAM_PATH,
    ServedCamera,
    served_camera_over,
)
from virtual_uav_camera.terrain import TERRAIN_FOLDER

from .a_built_page import a_built_page
from .a_pretend_autopilot import PretendAutopilot
from .a_pretend_web import PretendWeb
from .a_small_route import a_small_world

WIDTH_PX, HEIGHT_PX = 160, 120
ANY_FREE_PORT = 0
OVER_THE_ROUTE = {"latitude_deg": 50.78, "longitude_deg": 30.12, "agl_m": 400.0,
                  "yaw_deg": 90.0, "roll_deg": 0.0, "pitch_deg": 0.0}
FARTHER_ALONG = {**OVER_THE_ROUTE, "longitude_deg": 30.13}
SAID_AT_S = 42.5
ANSWERED_WITHIN_S = 10.0
FRAMES_OPENCV_IS_SENT_EVERY_S = 0.03
GROUND_OF_THE_PRETEND_WORLD_MSL_M = 120.0


@pytest.fixture()
def world(tmp_path: Path) -> Path:
    return _world(tmp_path)


def _world(tmp_path: Path, **changed: object) -> Path:
    return a_small_world(tmp_path, PretendWeb(), **({"camera": {
        "field_of_view_deg": 80, "width_px": WIDTH_PX, "height_px": HEIGHT_PX}} | changed))


@pytest.fixture()
def served(world: Path) -> Iterator[ServedCamera]:
    camera = served_camera_over(
        world, poses_at=f"udp://127.0.0.1:{ANY_FREE_PORT}", port=ANY_FREE_PORT)
    serving = threading.Thread(target=camera.serve_until_stopped, daemon=True)
    serving.start()
    yield camera
    camera.close()
    serving.join()


def _said(served: ServedCamera, pose: dict[str, float], **more: float) -> None:
    address = urllib.parse.urlsplit(served.poses_at)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as saying:
        saying.sendto(json.dumps({**pose, **more}).encode(), (address.hostname, address.port))


def _next_frame(stream: HTTPResponse) -> tuple[dict[str, str], UInt8Array]:
    """The next part of an MJPEG stream: its headers and its picture."""
    line = stream.readline()
    while line.strip() == b"":
        line = stream.readline()
    assert line.strip() == b"--frame", line
    headers: dict[str, str] = {}
    line = stream.readline()
    while line.strip():
        name, _, value = line.decode().partition(":")
        headers[name.strip()] = value.strip()
        line = stream.readline()
    picture = cv2.imdecode(
        np.frombuffer(stream.read(int(headers["Content-Length"])), np.uint8), cv2.IMREAD_COLOR)
    return headers, cast(UInt8Array, picture)


def test_poses_said_over_udp_come_out_as_frames_of_an_mjpeg_stream(served: ServedCamera) -> None:
    _said(served, OVER_THE_ROUTE, t=SAID_AT_S)

    with urllib.request.urlopen(served.address, timeout=ANSWERED_WITHIN_S) as stream:
        kind = stream.headers["Content-Type"]
        headers, picture = _next_frame(stream)
        _said(served, FARTHER_ALONG)
        headers_farther_along, farther_along = _next_frame(stream)

    assert kind == "multipart/x-mixed-replace; boundary=frame"
    assert headers["Content-Type"] == "image/jpeg"
    assert picture.shape == (HEIGHT_PX, WIDTH_PX, 3)
    assert json.loads(headers[POSE_HEADER]) == OVER_THE_ROUTE
    assert float(headers[EXPOSED_HEADER]) == SAID_AT_S
    assert json.loads(headers_farther_along[POSE_HEADER]) == FARTHER_ALONG
    assert not np.array_equal(farther_along, picture)


def test_a_height_above_sea_level_is_taken_above_the_world_s_terrain(served: ServedCamera) -> None:
    above_sea_level = {name: value for name, value in OVER_THE_ROUTE.items() if name != "agl_m"}
    _said(served, above_sea_level,
          altitude_msl_m=GROUND_OF_THE_PRETEND_WORLD_MSL_M + OVER_THE_ROUTE["agl_m"])

    with urllib.request.urlopen(served.address, timeout=ANSWERED_WITHIN_S) as stream:
        headers, _ = _next_frame(stream)

    assert json.loads(headers[POSE_HEADER])["agl_m"] == pytest.approx(OVER_THE_ROUTE["agl_m"])


def _a_free_udp_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as found:
        found.bind(("127.0.0.1", 0))
        return int(found.getsockname()[1])


def test_poses_read_over_mavlink_come_out_as_frames_too(world: Path) -> None:
    port = _a_free_udp_port()
    camera = served_camera_over(
        world, poses_at=f"mavlink:udpin:127.0.0.1:{port}", port=ANY_FREE_PORT)
    serving = threading.Thread(target=camera.serve_until_stopped, daemon=True)
    serving.start()
    true_pose = PretendAutopilot().true_pose(
        OVER_THE_ROUTE["latitude_deg"], OVER_THE_ROUTE["longitude_deg"],
        GROUND_OF_THE_PRETEND_WORLD_MSL_M + OVER_THE_ROUTE["agl_m"],
        yaw_deg=OVER_THE_ROUTE["yaw_deg"])
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sitl:
            sitl.sendto(true_pose, ("127.0.0.1", port))
            with urllib.request.urlopen(camera.address, timeout=ANSWERED_WITHIN_S) as stream:
                headers, picture = _next_frame(stream)
    finally:
        camera.close()
        serving.join()

    assert camera.poses_at == f"mavlink:udpin:127.0.0.1:{port}"
    assert picture.shape == (HEIGHT_PX, WIDTH_PX, 3)
    assert json.loads(headers[POSE_HEADER]) == pytest.approx(OVER_THE_ROUTE)


def test_poses_over_mavlink_need_a_world_with_terrain(world: Path) -> None:
    shutil.rmtree(world / TERRAIN_FOLDER)

    with pytest.raises(ValueError, match="terrain"):
        served_camera_over(world, poses_at="mavlink:udpin:127.0.0.1:0", port=ANY_FREE_PORT)


def test_the_frames_come_through_the_world_s_sensor(tmp_path: Path) -> None:
    def frame_of_a_world_with(sensor: dict[str, float]) -> UInt8Array:
        camera = served_camera_over(
            _world(tmp_path, sensor=sensor), poses_at=f"udp://127.0.0.1:{ANY_FREE_PORT}",
            port=ANY_FREE_PORT)
        serving = threading.Thread(target=camera.serve_until_stopped, daemon=True)
        serving.start()
        try:
            _said(camera, OVER_THE_ROUTE)
            with urllib.request.urlopen(camera.address, timeout=ANSWERED_WITHIN_S) as stream:
                return _next_frame(stream)[1]
        finally:
            camera.close()
            serving.join()

    steady = {"blur_px": 0.0, "noise_std": 0.0, "exposure_jitter": 0.0}
    sharp = frame_of_a_world_with(steady)
    blurred = frame_of_a_world_with(steady | {"blur_px": 3.0})

    assert np.array_equal(sharp, frame_of_a_world_with(steady))
    assert not np.array_equal(sharp, blurred)


def test_opencv_opens_the_stream_as_a_camera(served: ServedCamera) -> None:
    flying = threading.Event()
    flying.set()

    def keep_saying_poses() -> None:
        while flying.is_set():
            _said(served, OVER_THE_ROUTE)
            flying.wait(0)
            threading.Event().wait(FRAMES_OPENCV_IS_SENT_EVERY_S)

    saying = threading.Thread(target=keep_saying_poses, daemon=True)
    saying.start()
    try:
        capture = cv2.VideoCapture(served.address)
        read, frame = capture.read()
        capture.release()
    finally:
        flying.clear()
        saying.join()

    assert read and frame.shape == (HEIGHT_PX, WIDTH_PX, 3)


A_STAND_IN_FOR_FFMPEG = '''
import sys
from pathlib import Path
kept = Path(sys.argv[1])
(kept / "arguments").write_text("\\n".join(sys.argv[2:]))
if (kept / "refuses").exists():
    sys.exit((kept / "refuses").read_text())
with (kept / "frames").open("wb") as frames:
    for chunk in iter(lambda: sys.stdin.buffer.read1(65536), b""):
        frames.write(chunk)
        frames.flush()
'''
JPEG_OPENS_WITH = b"\xff\xd8\xff"
FRAMES_REACH_THE_DEVICE_WITHIN_S = 10.0


@pytest.fixture()
def stand_in_ffmpeg(tmp_path: Path) -> tuple[list[str], Path]:
    """A program run in ffmpeg's place, and the folder it keeps what it was given in."""
    kept = tmp_path / "given-to-ffmpeg"
    kept.mkdir()
    program = tmp_path / "stand_in_ffmpeg.py"
    program.write_text(A_STAND_IN_FOR_FFMPEG, encoding="utf-8")
    return [sys.executable, str(program), str(kept)], kept


def _until(holds: Callable[[], bool]) -> bool:
    waited_until = time.monotonic() + FRAMES_REACH_THE_DEVICE_WITHIN_S
    while not holds() and time.monotonic() < waited_until:
        time.sleep(0.02)
    return holds()


def test_the_frames_are_copied_into_a_camera_device_through_ffmpeg(
        world: Path, stand_in_ffmpeg: tuple[list[str], Path]) -> None:
    ffmpeg, kept = stand_in_ffmpeg
    camera = served_camera_over(
        world, poses_at=f"udp://127.0.0.1:{ANY_FREE_PORT}", port=ANY_FREE_PORT, device="/dev/video10", ffmpeg=ffmpeg)
    serving = threading.Thread(target=camera.serve_until_stopped, daemon=True)
    serving.start()
    try:
        _said(camera, OVER_THE_ROUTE)
        with urllib.request.urlopen(camera.address, timeout=ANSWERED_WITHIN_S) as stream:
            _, served_picture = _next_frame(stream)
        assert _until(lambda: (kept / "frames").exists()
                      and (kept / "frames").read_bytes().startswith(JPEG_OPENS_WITH))
    finally:
        camera.close()
        serving.join()

    assert (kept / "arguments").read_text().split("\n") == [
        "-loglevel", "error", "-f", "mjpeg", "-framerate", "30", "-i", "-",
        "-c:v", "copy", "-f", "v4l2", "/dev/video10"]
    written = cast(UInt8Array, cv2.imdecode(
        np.frombuffer((kept / "frames").read_bytes(), np.uint8), cv2.IMREAD_COLOR))
    assert np.array_equal(written, served_picture), "the device gets the frame the stream serves"


def test_a_device_that_takes_no_frames_is_said_once_and_the_stream_goes_on(
        world: Path, stand_in_ffmpeg: tuple[list[str], Path],
        capsys: pytest.CaptureFixture[str]) -> None:
    ffmpeg, kept = stand_in_ffmpeg
    (kept / "refuses").write_text("/dev/video10: Permission denied")
    camera = served_camera_over(
        world, poses_at=f"udp://127.0.0.1:{ANY_FREE_PORT}", port=ANY_FREE_PORT, device="/dev/video10", ffmpeg=ffmpeg)
    serving = threading.Thread(target=camera.serve_until_stopped, daemon=True)
    serving.start()
    try:
        with urllib.request.urlopen(camera.address, timeout=ANSWERED_WITHIN_S) as stream:
            for pose in (OVER_THE_ROUTE, FARTHER_ALONG, OVER_THE_ROUTE, FARTHER_ALONG):
                _said(camera, pose)
                _next_frame(stream)
    finally:
        camera.close()
        serving.join()

    said = capsys.readouterr().err
    assert said.count("/dev/video10: Permission denied") == 1


def test_a_camera_device_needs_ffmpeg(world: Path) -> None:
    with pytest.raises(ValueError, match="ffmpeg"):
        served_camera_over(
            world, poses_at=f"udp://127.0.0.1:{ANY_FREE_PORT}", port=ANY_FREE_PORT, device="/dev/video10",
            ffmpeg=["no-such-program-as-this"])


def test_the_frames_are_shown_on_the_interface_s_page_with_their_pose_and_world(
        world: Path, tmp_path: Path) -> None:
    interface = ServedInterface(
        tmp_path / "interface", PretendWeb(), port=ANY_FREE_PORT,
        built_page=a_built_page(tmp_path / "page"))
    listening = threading.Thread(target=interface.serve_until_stopped, daemon=True)
    listening.start()
    camera = served_camera_over(
        world, poses_at=f"udp://127.0.0.1:{ANY_FREE_PORT}", port=ANY_FREE_PORT,
        live_view=interface.address)
    serving = threading.Thread(target=camera.serve_until_stopped, daemon=True)
    serving.start()
    try:
        _said(camera, OVER_THE_ROUTE)
        assert _until(lambda: interface.interface.live_flight.frame_other_than(None, 0.0)
                      is not None)
        shown = interface.interface.live_flight.frame_other_than(None, 0.0)
    finally:
        camera.close()
        serving.join()
        interface.close()
        listening.join()

    assert shown is not None
    assert shown.pose is not None
    assert json.loads(pose_on_the_wire(shown.pose)) == OVER_THE_ROUTE
    assert shown.world == world.name
    picture = cast(UInt8Array, cv2.imdecode(
        np.frombuffer(shown.picture, np.uint8), cv2.IMREAD_COLOR))
    assert picture.shape == (HEIGHT_PX, WIDTH_PX, 3)


def test_the_camera_command_shows_the_frames_only_on_an_interface_s_web_address(
        world: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["camera", "--world", str(world), "--poses", "udp://127.0.0.1:0", "--port", "0",
                 "--live-view", "udp://127.0.0.1:5600"]) == NOT_DONE
    assert "http://" in capsys.readouterr().err


def test_nothing_but_the_stream_is_served(served: ServedCamera) -> None:
    elsewhere = served.address.removesuffix(STREAM_PATH) + "/"

    with pytest.raises(urllib.error.HTTPError) as refusal:
        urllib.request.urlopen(elsewhere, timeout=ANSWERED_WITHIN_S)

    assert refusal.value.code == 404
    assert STREAM_PATH in json.loads(refusal.value.read())["error"]


def test_the_camera_command_says_why_it_could_not_serve_a_camera(
        tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert main(["camera", "--world", str(tmp_path / "no-world-here")]) == NOT_DONE
    assert "no-world-here" in capsys.readouterr().err


def test_poses_come_from_udp_or_from_standard_input_and_nowhere_else(world: Path) -> None:
    with pytest.raises(ValueError, match=r"udp://.*mavlink:"):
        served_camera_over(world, poses_at="tcp://127.0.0.1:9", port=ANY_FREE_PORT)
