"""A flight's camera shown live: the frames it sends to the interface, and the page's wait
for the newest of them."""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Iterator
from pathlib import Path
from typing import cast

import cv2
import numpy as np
import pytest

from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.interface import ServedInterface
from virtual_uav_camera.live_flight import (
    FRAME_NUMBER_HEADER,
    LIVE_FRAMES_PATH,
    NEWEST_LIVE_FRAME_PATH,
    WORLD_HEADER,
    LiveViewOnThePage,
)
from virtual_uav_camera.pose import POSE_HEADER, Pose, pose_off_the_wire, pose_on_the_wire

from .a_built_page import a_built_page
from .a_pretend_web import PretendWeb
from .a_small_route import a_small_world

POSE = Pose(50.78, 30.12, 400.0, yaw_deg=90.0, roll_deg=12.0, pitch_deg=-3.0)
A_SHORT_WAIT_S = 0.2
A_LONG_WAIT_S = 5.0
ARRIVES_WITHIN_S = 3.0
NO_ONE_LISTENS_AT = "http://127.0.0.1:9"
FRAMES_SHOWN_TO_NO_ONE = 200
NEVER_HELD_LONGER_THAN_S = 0.5


def _a_frame(shade: int) -> bytes:
    encoded, data = cv2.imencode(".jpg", np.full((24, 32, 3), shade, np.uint8))
    assert encoded
    return cast(UInt8Array, data).tobytes()


FIRST_FRAME, SECOND_FRAME = _a_frame(40), _a_frame(200)


@pytest.fixture()
def world(tmp_path: Path) -> Path:
    return a_small_world(tmp_path, PretendWeb())


@pytest.fixture()
def served(tmp_path: Path) -> Iterator[ServedInterface]:
    interface = ServedInterface(
        tmp_path / "worlds", PretendWeb(), port=0, built_page=a_built_page(tmp_path / "page"))
    listening = threading.Thread(target=interface.serve_until_stopped, daemon=True)
    listening.start()
    yield interface
    interface.close()
    listening.join()


def _sent(served: ServedInterface, picture: bytes, headers: dict[str, str] | None = None,
          kind: str = "image/jpeg") -> int:
    request = urllib.request.Request(
        served.address.rstrip("/") + LIVE_FRAMES_PATH, data=picture,
        headers={"Content-Type": kind, **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return int(answer.status)
    except urllib.error.HTTPError as refusal:
        return refusal.code


def _newest(served: ServedInterface, after: str | None = None,
            wait_s: float = A_SHORT_WAIT_S) -> tuple[int, dict[str, str], bytes]:
    asked = f"?wait_s={wait_s}" + ("" if after is None else f"&after={after}")
    with urllib.request.urlopen(
            served.address.rstrip("/") + NEWEST_LIVE_FRAME_PATH + asked, timeout=30) as answer:
        return answer.status, dict(answer.headers.items()), answer.read()


def test_nothing_is_handed_out_before_a_flight_sent_a_frame(served: ServedInterface) -> None:
    status, _, body = _newest(served)

    assert (status, body) == (204, b"")


def test_the_newest_frame_a_flight_sent_is_handed_out_with_its_pose_and_its_world(
        served: ServedInterface, world: Path) -> None:
    assert _sent(served, FIRST_FRAME) == 204
    assert _sent(served, SECOND_FRAME, {
        POSE_HEADER: pose_on_the_wire(POSE), WORLD_HEADER: world.name}) == 204

    status, headers, body = _newest(served)

    assert status == 200 and headers["Content-Type"] == "image/jpeg"
    assert body == SECOND_FRAME
    assert pose_off_the_wire(headers[POSE_HEADER]) == POSE
    assert headers[WORLD_HEADER] == world.name


def test_a_frame_sent_with_no_pose_and_no_world_is_handed_out_without_them(
        served: ServedInterface) -> None:
    _sent(served, FIRST_FRAME)

    status, headers, body = _newest(served)

    assert (status, body) == (200, FIRST_FRAME)
    assert POSE_HEADER not in headers and WORLD_HEADER not in headers


def test_whoever_holds_the_newest_frame_waits_for_the_next_and_is_told_when_none_comes(
        served: ServedInterface) -> None:
    _sent(served, FIRST_FRAME)
    held = _newest(served)[1][FRAME_NUMBER_HEADER]

    asked_at = time.monotonic()
    status, _, body = _newest(served, after=held, wait_s=A_SHORT_WAIT_S)

    assert (status, body) == (204, b"")
    assert time.monotonic() - asked_at >= A_SHORT_WAIT_S


def test_whoever_waits_is_handed_the_next_frame_as_it_arrives(served: ServedInterface) -> None:
    _sent(served, FIRST_FRAME)
    held = _newest(served)[1][FRAME_NUMBER_HEADER]
    handed: list[tuple[int, dict[str, str], bytes]] = []
    waiting = threading.Thread(
        target=lambda: handed.append(_newest(served, after=held, wait_s=A_LONG_WAIT_S)))

    asked_at = time.monotonic()
    waiting.start()
    _sent(served, SECOND_FRAME)
    waiting.join()

    assert handed[0][0] == 200 and handed[0][2] == SECOND_FRAME
    assert handed[0][1][FRAME_NUMBER_HEADER] != held
    assert time.monotonic() - asked_at < ARRIVES_WITHIN_S


@pytest.mark.parametrize(("picture", "kind", "headers"), [
    (FIRST_FRAME, "text/plain", {}),
    (b"not a picture", "image/jpeg", {}),
    (b"", "image/jpeg", {}),
    (FIRST_FRAME, "image/jpeg", {POSE_HEADER: "somewhere"}),
    (FIRST_FRAME, "image/jpeg", {POSE_HEADER: json.dumps({"latitude_deg": 50.78})}),
])
def test_what_is_not_a_frame_of_a_flight_is_refused_and_not_handed_out(
        served: ServedInterface, picture: bytes, kind: str, headers: dict[str, str]) -> None:
    assert _sent(served, picture, headers, kind) == 400
    assert _newest(served)[0] == 204


def test_the_frames_a_camera_shows_arrive_with_the_pose_each_was_drawn_from_and_its_world(
        served: ServedInterface, world: Path) -> None:
    view = LiveViewOnThePage(served.address, world=world)

    view.show(FIRST_FRAME, POSE)
    waited_until = time.monotonic() + ARRIVES_WITHIN_S
    status, headers, body = _newest(served)
    while status != 200 and time.monotonic() < waited_until:
        status, headers, body = _newest(served)
    view.close()

    assert (status, body) == (200, FIRST_FRAME)
    assert pose_off_the_wire(headers[POSE_HEADER]) == POSE
    assert headers[WORLD_HEADER] == world.name


def test_a_camera_no_one_listens_to_is_never_held() -> None:
    view = LiveViewOnThePage(NO_ONE_LISTENS_AT)

    shown_from = time.monotonic()
    for _ in range(FRAMES_SHOWN_TO_NO_ONE):
        view.show(FIRST_FRAME, None)
    held_for_s = time.monotonic() - shown_from
    view.close()

    assert held_for_s < NEVER_HELD_LONGER_THAN_S


@pytest.mark.parametrize("address", ["127.0.0.1:5600", "udp://127.0.0.1:5600", "http://"])
def test_a_view_on_the_page_goes_to_the_interface_s_web_address(address: str) -> None:
    with pytest.raises(ValueError, match="http://"):
        LiveViewOnThePage(address)
