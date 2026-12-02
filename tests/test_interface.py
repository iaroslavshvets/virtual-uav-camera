"""The web interface: the page and what it asks for, served from a folder of worlds."""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator
from datetime import date
from pathlib import Path
from typing import cast

import cv2
import numpy as np
import pytest

from virtual_uav_camera.__main__ import NOT_DONE, main
from virtual_uav_camera.arrays import UInt8Array
from virtual_uav_camera.interface import PageNotBuilt, ServedInterface
from virtual_uav_camera.pose import POSE_HEADER
from virtual_uav_camera.settings import WorldSettings
from virtual_uav_camera.sun import SUN_HEADER
from virtual_uav_camera.world_folder import ROUTE_FILE

from .a_built_page import BESIDE_THE_PAGE, a_built_page
from .a_pretend_sentinel import (
    AUTUMN_BROWN,
    SUMMER_GREEN,
    SUMMER_GREEN_ON_A_CAMERA,
    PretendGroundAndSentinel,
    PretendSentinel,
    a_picture_taken,
)
from .a_pretend_web import PretendWeb
from .a_small_route import SETTINGS, WAYPOINTS, a_small_world

WIDTH_PX, HEIGHT_PX = 160, 120
PLANNED_AGL_M = 400.0
CREATED_WITHIN_S = 20.0
STEADY = {"blur_px": 0.0, "noise_std": 0.0, "exposure_jitter": 0.0}
FRAME = f"frame.jpg?along=0.6&width={WIDTH_PX}&height={HEIGHT_PX}"


def _web() -> PretendGroundAndSentinel:
    """The pretend web, and with it Sentinel-2's pictures of the small route's ground: a
    clouded one of 8 July 2026 and a clear summer one of 13 July."""
    return PretendGroundAndSentinel(PretendSentinel(
        a_picture_taken(date(2026, 7, 8), AUTUMN_BROWN, cloud_share=1.0),
        a_picture_taken(date(2026, 7, 13), SUMMER_GREEN)), PretendWeb())


@pytest.fixture()
def served(tmp_path: Path) -> Iterator[ServedInterface]:
    a_small_world(tmp_path, PretendWeb(), sensor=STEADY)
    interface = ServedInterface(
        tmp_path / "worlds", _web(), port=0, built_page=a_built_page(tmp_path / "page"))
    listening = threading.Thread(target=interface.serve_until_stopped, daemon=True)
    listening.start()
    yield interface
    interface.close()
    listening.join()


@pytest.fixture()
def small(served: ServedInterface) -> str:
    [name] = served.interface.world_names()
    return name


def _once_made(served: ServedInterface, started: dict[str, object]) -> dict[str, object]:
    """What became of a world the interface started creating, once it is no longer at it."""
    waited_until = time.monotonic() + CREATED_WITHIN_S
    creation = _json(served, f"/api/creations/{started['creation']}")
    while creation["state"] == "creating" and time.monotonic() < waited_until:
        time.sleep(0.05)
        creation = _json(served, f"/api/creations/{started['creation']}")
    return creation


def _got(served: ServedInterface, path: str) -> tuple[int, dict[str, str], bytes]:
    try:
        with urllib.request.urlopen(served.address.rstrip("/") + path, timeout=30) as answer:
            return answer.status, dict(answer.headers.items()), answer.read()
    except urllib.error.HTTPError as refusal:
        return refusal.code, dict(refusal.headers.items()), refusal.read()


def _json(served: ServedInterface, path: str) -> dict[str, object]:
    status, _, body = _got(served, path)
    assert status == 200, body
    return cast(dict[str, object], json.loads(body))


def _picture(body: bytes) -> UInt8Array:
    return cast(UInt8Array, cv2.imdecode(np.frombuffer(body, np.uint8), cv2.IMREAD_COLOR))


def _looked(look: dict[str, object]) -> str:
    return "&look=" + urllib.parse.quote(json.dumps(look))


def _posted(served: ServedInterface, body: object,
            path: str = "api/creations") -> tuple[int, dict[str, object]]:
    request = urllib.request.Request(
        served.address + path, data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=30) as answer:
            return answer.status, cast(dict[str, object], json.loads(answer.read()))
    except urllib.error.HTTPError as refusal:
        return refusal.code, cast(dict[str, object], json.loads(refusal.read()))


@pytest.mark.parametrize(("path", "kind", "holds"), [
    ("/", "text/html", b"Virtual UAV camera"),
    ("/assets/page-1a2b3c.css", "text/css", b"margin"),
    ("/assets/page-1a2b3c.js", "text/javascript", b"/api/worlds"),
])
def test_the_built_page_and_its_files_are_served(
        served: ServedInterface, path: str, kind: str, holds: bytes) -> None:
    status, headers, body = _got(served, path)

    assert status == 200
    assert headers["Content-Type"].startswith(kind)
    assert holds in body


@pytest.mark.parametrize("path", [
    "/world.py", "/../world.py", "/api/nothing", "/interface", "/assets", "/assets/",
    f"/../{BESIDE_THE_PAGE}", f"/assets/../../{BESIDE_THE_PAGE}",
    f"/assets/%2e%2e/%2e%2e/{BESIDE_THE_PAGE}",
])
def test_nothing_but_the_built_page_is_served(served: ServedInterface, path: str) -> None:
    assert _got(served, path)[0] == 404


def test_a_page_that_was_never_built_is_not_served(tmp_path: Path) -> None:
    with pytest.raises(PageNotBuilt, match="npm run build"):
        ServedInterface(
            tmp_path / "worlds", PretendWeb(), port=0, built_page=tmp_path / "no-page")


def test_the_command_says_how_to_build_a_page_that_was_never_built(
        tmp_path: Path, monkeypatch: pytest.MonkeyPatch,
        capsys: pytest.CaptureFixture[str]) -> None:
    monkeypatch.setattr("virtual_uav_camera.interface.BUILT_PAGE_FOLDER", tmp_path / "no-page")

    status = main(["interface", "--worlds", str(tmp_path / "worlds"), "--port", "0"], PretendWeb())

    assert status == NOT_DONE
    assert "npm run build" in capsys.readouterr().err


def test_the_page_is_given_every_setting_s_default(served: ServedInterface) -> None:
    assert _json(served, "/api/settings") == WorldSettings().record()


def test_the_worlds_in_the_folder_are_listed_with_what_they_were_created_from(
        served: ServedInterface, small: str) -> None:
    worlds = cast(list[dict[str, object]], _json(served, "/api/worlds")["worlds"])

    assert [world["name"] for world in worlds] == [small]
    record = cast(dict[str, dict[str, object]], worlds[0]["record"])
    assert record["imagery"]["taken"] == ["2017-05-05"]
    assert record["imagery"]["current_picture_taken"] == ["2022-02-28"]
    assert record["settings"]["camera"] == WorldSettings.from_record(
        SETTINGS).record()["camera"]


def test_a_world_is_described_by_its_route_its_settings_and_the_ground_it_holds(
        served: ServedInterface, small: str) -> None:
    world = _json(served, f"/api/worlds/{small}")
    route = cast(list[list[float]], world["route"])
    bounds = cast(dict[str, float], world["bounds"])
    settings = cast(dict[str, dict[str, object]], world["record"])["settings"]

    assert route == [[50.78, 30.1], [50.78, 30.104], [50.78, 30.14]]
    assert cast(dict[str, float], settings["camera"])["field_of_view_deg"] == 80.0
    assert cast(float, world["length_m"]) == pytest.approx(2_813.0, rel=0.01)
    for latitude, longitude in route:
        assert bounds["south"] < latitude < bounds["north"]
        assert bounds["west"] < longitude < bounds["east"]


def test_a_world_s_overview_is_a_picture_of_all_its_imagery(
        served: ServedInterface, small: str) -> None:
    status, headers, body = _got(served, f"/api/worlds/{small}/overview.jpg")

    assert status == 200 and headers["Content-Type"] == "image/jpeg"
    overview = _picture(body)
    assert max(overview.shape[:2]) > 200
    assert float(overview.std()) > 1.0, "the overview shows the imagery, not one colour"


def test_a_frame_is_drawn_at_the_planned_pose_along_the_route(
        served: ServedInterface, small: str) -> None:
    status, headers, body = _got(served, f"/api/worlds/{small}/{FRAME}")

    assert status == 200 and headers["Content-Type"] == "image/jpeg"
    assert _picture(body).shape == (HEIGHT_PX, WIDTH_PX, 3)
    pose = json.loads(headers[POSE_HEADER])
    assert pose["agl_m"] == pytest.approx(PLANNED_AGL_M, rel=0.01)
    assert pose["yaw_deg"] == pytest.approx(90.0, abs=0.1)
    assert 30.104 < pose["longitude_deg"] < 30.14


def test_a_frame_is_drawn_at_the_height_and_attitude_the_page_sets(
        served: ServedInterface, small: str) -> None:
    _, headers, _ = _got(
        served, f"/api/worlds/{small}/{FRAME}&agl_m=250&turned_deg=-30&roll_deg=20&pitch_deg=5")

    pose = json.loads(headers[POSE_HEADER])
    assert (pose["agl_m"], pose["roll_deg"], pose["pitch_deg"]) == (250.0, 20.0, 5.0)
    assert pose["yaw_deg"] == pytest.approx(60.0, abs=0.1)


def test_a_frame_is_drawn_the_same_twice_under_the_world_s_own_look(
        served: ServedInterface, small: str) -> None:
    once = _got(served, f"/api/worlds/{small}/{FRAME}")[2]

    assert np.array_equal(_picture(once), _picture(_got(served, f"/api/worlds/{small}/{FRAME}")[2]))


def test_a_look_the_page_tries_changes_the_frame_and_not_the_world(
        served: ServedInterface, small: str) -> None:
    clear = _picture(_got(served, f"/api/worlds/{small}/{FRAME}")[2]).astype(np.float64)
    in_fog = _picture(_got(served, f"/api/worlds/{small}/{FRAME}" + _looked(
        {"air": {"fog": 1.0}, "sensor": STEADY}))[2]).astype(np.float64)

    assert float(in_fog.std()) < float(clear.std()), "fog takes contrast out of the picture"
    assert np.array_equal(
        clear, _picture(_got(served, f"/api/worlds/{small}/{FRAME}")[2]).astype(np.float64))


def test_a_frame_tried_at_a_moment_is_lit_by_the_sun_of_that_moment(
        served: ServedInterface, small: str) -> None:
    frame = f"/api/worlds/{small}/{FRAME}"

    _, at_noon, noon_frame = _got(
        served, frame + _looked({"time": "2026-07-10T10:00:00Z", "sensor": STEADY}))
    _, at_dusk, dusk_frame = _got(
        served, frame + _looked({"time": "2026-07-10T19:15:00Z", "sensor": STEADY}))
    _, with_no_moment, _ = _got(served, frame)

    noon_sun, dusk_sun = json.loads(at_noon[SUN_HEADER]), json.loads(at_dusk[SUN_HEADER])
    assert noon_sun["elevation_deg"] == pytest.approx(61.5, abs=0.5)
    assert noon_sun["azimuth_deg"] == pytest.approx(177.0, abs=3.0)
    assert -9.0 < dusk_sun["elevation_deg"] < -5.0
    assert float(_picture(dusk_frame).mean()) < 0.5 * float(_picture(noon_frame).mean())
    assert SUN_HEADER not in with_no_moment


@pytest.mark.parametrize("look", [
    {"time": "teatime"}, {"time": "2026-07-10T10:00:00"}, {"camera": {"width_px": 64}},
    {"air": {"fog": 3}}, {"sensor": {"gain": 2}}, ["air"],
])
def test_a_look_that_is_no_look_is_refused(
        served: ServedInterface, small: str, look: object) -> None:
    status, _, _ = _got(served, f"/api/worlds/{small}/{FRAME}" + _looked(
        cast(dict[str, object], look)))

    assert status == 400


@pytest.mark.parametrize(("path", "status"), [
    ("/api/worlds/missing", 404),
    ("/api/worlds/missing/frame.jpg", 404),
    ("/api/creations/none", 404),
])
def test_what_cannot_be_answered_says_so(served: ServedInterface, path: str, status: int) -> None:
    answered, _, body = _got(served, path)

    assert answered == status
    assert "error" in json.loads(body)


@pytest.mark.parametrize("asked", ["along=half", "width=4"])
def test_a_frame_asked_for_in_a_way_that_cannot_be_drawn_is_refused(
        served: ServedInterface, small: str, asked: str) -> None:
    answered, _, body = _got(served, f"/api/worlds/{small}/frame.jpg?{asked}")

    assert answered == 400
    assert "error" in json.loads(body)


def test_a_world_is_created_from_the_route_and_the_settings_the_page_sends(
        served: ServedInterface, small: str) -> None:
    settings = SETTINGS | {"sensor": {"blur_px": 2.0}}
    status, started = _posted(served, {"route": WAYPOINTS, "settings": settings})
    assert status == 202

    creation = _once_made(served, started)

    assert creation["state"] == "created", creation
    created = cast(str, creation["world"])
    assert created == started["world"]
    worlds = cast(list[dict[str, object]], _json(served, "/api/worlds")["worlds"])
    assert sorted(str(world["name"]) for world in worlds) == sorted([small, created])
    assert (served.interface.worlds / created / ROUTE_FILE).read_text() == WAYPOINTS
    assert cast(dict[str, object], _json(served, f"/api/worlds/{created}")["record"])[
        "settings"] == WorldSettings.from_record(settings).record()
    assert _got(served, f"/api/worlds/{created}/{FRAME}")[0] == 200


def test_a_world_asked_for_again_is_the_one_already_made(
        served: ServedInterface, small: str) -> None:
    _, started = _posted(served, {"route": WAYPOINTS, "settings": SETTINGS | {"sensor": STEADY}})

    assert started["world"] == small
    assert _once_made(served, started)["state"] == "created"
    assert served.interface.world_names() == [small]


def test_a_route_that_cannot_be_read_fails_its_creation_and_leaves_no_world(
        served: ServedInterface, small: str) -> None:
    _, started = _posted(served, {"route": "not waypoints", "settings": SETTINGS})

    creation = _once_made(served, started)

    assert creation["state"] == "failed"
    assert "QGC WPL 110" in cast(str, creation["error"])
    assert served.interface.world_names() == [small]


def test_a_world_is_created_in_the_colour_of_the_season_the_page_picks(
        served: ServedInterface) -> None:
    _, started = _posted(served, {"route": WAYPOINTS, "settings": SETTINGS | {
        "season": "2026-07-10", "sensor": STEADY}})

    made = _once_made(served, started)

    assert made["state"] == "created", made
    summer = cast(str, made["world"])
    season = cast(dict[str, object], cast(dict[str, object], _json(
        served, f"/api/worlds/{summer}")["record"])["season"])
    assert (season["asked"], season["taken"]) == ("2026-07-10", "2026-07-13")
    blue, green, red = _picture(
        _got(served, f"/api/worlds/{summer}/{FRAME}")[2]).reshape(-1, 3).mean(axis=0)
    assert (red, green, blue) == pytest.approx(SUMMER_GREEN_ON_A_CAMERA, abs=4.0)


def test_a_season_that_no_clear_day_shows_fails_and_leaves_no_world(
        served: ServedInterface, small: str) -> None:
    _, started = _posted(served, {"route": WAYPOINTS, "settings": SETTINGS | {
        "season": "2025-01-10"}})

    made = _once_made(served, started)

    assert made["state"] == "failed"
    assert "no picture" in cast(str, made["error"])
    assert served.interface.world_names() == [small]


@pytest.mark.parametrize("body", [
    {"settings": SETTINGS},
    {"route": 1, "settings": SETTINGS},
    {"route": WAYPOINTS, "settings": {"lens": {}}},
    {"route": WAYPOINTS, "settings": {"season": "mid-July"}},
    ["route"],
])
def test_a_creation_the_interface_will_not_start_is_refused(
        served: ServedInterface, body: object) -> None:
    refused, answer = _posted(served, body)

    assert refused == 400
    assert "error" in answer


def test_a_world_is_created_like_another_under_the_look_the_page_tried(
        served: ServedInterface, small: str) -> None:
    look = {"time": "2026-07-10T18:00:00+00:00", "air": {"fog": 0.4},
            "sensor": STEADY | {"blur_px": 1.5}}
    status, started = _posted(served, {"look": look}, f"api/worlds/{small}/creations")
    assert status == 202

    made = _once_made(served, started)

    assert made["state"] == "created", made
    alike = cast(str, made["world"])
    assert alike == started["world"] != small
    original, created = (cast(dict[str, object], _json(served, f"/api/worlds/{name}")["record"])
                         for name in (small, alike))
    assert created["settings"] == WorldSettings.from_record(
        cast(dict[str, object], original["settings"]) | look).record()
    assert created["ground_sha256"] == original["ground_sha256"]
    assert (served.interface.worlds / alike / ROUTE_FILE).read_text() == WAYPOINTS


@pytest.mark.parametrize(("world", "body", "status"), [
    (None, {"look": {"camera": {"field_of_view_deg": 30}}}, 400),
    (None, {"look": "dusk"}, 400),
    (None, {}, 400),
    ("no-such-world", {"look": {}}, 404),
])
def test_a_world_like_another_the_interface_will_not_create_is_refused(
        served: ServedInterface, small: str, world: str | None, body: object,
        status: int) -> None:
    refused, answer = _posted(served, body, f"api/worlds/{world or small}/creations")

    assert refused == status
    assert "error" in answer
