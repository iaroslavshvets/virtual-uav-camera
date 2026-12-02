"""The web interface: one page, served to a browser on this machine, to create worlds, look at
what they hold, and see the frames their camera draws along their route, under the world's
look or a look being tried before a world is created with it."""
from __future__ import annotations

import csv
import json
import math
import re
import shutil
import threading
import urllib.parse
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import cast, override

import numpy as np

from .arrays import UInt8Array
from .drawing import WorldCamera, camera_over
from .live_flight import (
    FRAME_NUMBER_HEADER,
    JPEG_KIND,
    LARGEST_FRAME_BYTES,
    LIVE_FRAMES_PATH,
    NEWEST_LIVE_FRAME_PATH,
    WORLD_HEADER,
    LiveFlight,
)
from .places import METRES_PER_DEGREE
from .planned_flight import PlannedFlight
from .pose import POSE_HEADER, Pose, pose_off_the_wire, pose_on_the_wire
from .settings import Look, WorldSettings
from .sun import SUN_HEADER, Sun
from .terrain_tiles import ground_under_the_aircraft, terrain_tiles_of
from .web import Web
from .world import create_world, route_points_of, world_name, world_record
from .world_folder import BEING_CREATED_SUFFIX, ROUTE_FILE, TILES_FILE, WORLD_FILE

DEFAULT_PORT = 8765
THIS_MACHINE = "127.0.0.1"
BUILT_PAGE_FOLDER = Path(__file__).with_name("page")
PAGE_ENTRY = "index.html"
PAGE_FILE_KINDS = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}
ANY_OTHER_PAGE_FILE_KIND = "application/octet-stream"
WORLD_NAME = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
UPLOADS_FOLDER = ".uploads"
UPLOADED_ROUTE_FILE = "route.waypoints"
LARGEST_REQUEST_BYTES = 2_000_000
OVERVIEW_LONGEST_SIDE_PX = 1400
OVERVIEW_GROUND_WITHOUT_IMAGERY = 238
SMALLEST_FRAME_SIDE_PX = 64
LARGEST_FRAME_SIDE_PX = 1920
JPEG_QUALITY = 88
SEA_LEVEL_M = 0.0
LOWEST_DRAWN_AGL_M = 1.0
FULL_TURN_DEG = 360.0
LOOK_ASKED = "look"
LOOK_SECTIONS = {"time", "air", "sensor"}
CREATIONS_PATH = "/api/creations"
CREATING, CREATED, NOT_CREATED = "creating", "created", "failed"


class Refused(Exception):
    """A request the interface does not serve, and the status it answers with."""

    def __init__(self, status: HTTPStatus, why: str) -> None:
        super().__init__(why)
        self.status = status


class PageNotBuilt(ValueError):
    """The page the interface serves is built from its sources, and has not been."""

    def __init__(self, built_page: Path) -> None:
        super().__init__(
            f"there is no built page in {built_page}: run `npm install` and `npm run build` "
            "in the page folder of the repository")


def _file_of_the_built_page(built_page: Path, asked: str) -> Path | None:
    """The file of the built page an address asks for, if it is one of the page's."""
    named = PAGE_ENTRY if asked == "/" else urllib.parse.unquote(asked).lstrip("/")
    file = (built_page / named).resolve()
    return file if file.is_relative_to(built_page.resolve()) and file.is_file() else None


@dataclass
class Creation:
    world: str
    state: str = CREATING
    said: str = "starting"
    error: str | None = None


class OpenWorld:
    """A world the interface draws: what it holds, the flight planned over it, and the
    cameras that have drawn it, one for each frame size and look asked for."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.record = world_record(folder)
        self.settings = WorldSettings.from_record(self.record["settings"])
        terrain = terrain_tiles_of(folder)
        self.flight = PlannedFlight.of(
            route_points_of(folder),
            ground_under_the_aircraft(terrain, lambda _latitude, _longitude: SEA_LEVEL_M))
        with (folder / TILES_FILE).open(newline="", encoding="utf-8") as file:
            self.tiles = [
                (row["filename"], float(row["center_latitude"]), float(row["center_longitude"]),
                 float(row["covered_meters"])) for row in csv.DictReader(file)]
        if not self.tiles:
            raise ValueError(f"{folder} lists no imagery")
        souths, wests, norths, easts = zip(*(
            _square_bounds(latitude, longitude, side_m)
            for _, latitude, longitude, side_m in self.tiles), strict=True)
        self.south, self.west, self.north, self.east = (
            min(souths), min(wests), max(norths), max(easts))
        self._cameras: dict[tuple[int, int, str], WorldCamera] = {}
        self._drawing = threading.Lock()
        self._overview: bytes | None = None

    def described(self) -> dict[str, object]:
        return {
            "name": self.folder.name,
            "record": self.record,
            "route": [list(place) for place in self.flight.track()],
            "length_m": self.flight.length_m,
            "bounds": {"south": self.south, "west": self.west,
                       "north": self.north, "east": self.east},
        }

    def frame(self, pose: Pose, width_px: int, height_px: int, look: Look) -> bytes:
        """The JPEG of the frame the world's camera sees from ``pose`` under ``look``."""
        with self._drawing:
            key = (width_px, height_px, json.dumps(
                self.settings.with_look(look).record(), sort_keys=True))
            if key not in self._cameras:
                self._cameras[key] = camera_over(
                    self.folder, look=look, width_px=width_px, height_px=height_px,
                    exposure_jitter=0.0)
            picture = self._cameras[key].frame(pose)
        return _jpeg(picture)

    def overview(self) -> bytes:
        """A small picture of all the world's imagery, north up, its sides the bounds."""
        with self._drawing:
            if self._overview is None:
                self._overview = self._overview_drawn()
            return self._overview

    def _overview_drawn(self) -> bytes:
        import cv2

        north_south_m = (self.north - self.south) * METRES_PER_DEGREE
        east_west_m = ((self.east - self.west) * METRES_PER_DEGREE
                       * math.cos(math.radians((self.north + self.south) / 2.0)))
        metres_per_pixel = max(north_south_m, east_west_m) / OVERVIEW_LONGEST_SIDE_PX
        height = max(1, round(north_south_m / metres_per_pixel))
        width = max(1, round(east_west_m / metres_per_pixel))
        overview: UInt8Array = np.full(
            (height, width, 3), OVERVIEW_GROUND_WITHOUT_IMAGERY, np.uint8)
        for name, latitude, longitude, side_m in self.tiles:
            tile = cv2.imread(str(self.folder / name), cv2.IMREAD_COLOR)
            if tile is None:
                raise ValueError(f"{name} is not a picture")
            south, west, north, east = _square_bounds(latitude, longitude, side_m)
            left = round((west - self.west) / (self.east - self.west) * width)
            right = round((east - self.west) / (self.east - self.west) * width)
            top = round((self.north - north) / (self.north - self.south) * height)
            bottom = round((self.north - south) / (self.north - self.south) * height)
            left, top = max(left, 0), max(top, 0)
            right, bottom = min(max(right, left + 1), width), min(max(bottom, top + 1), height)
            if right <= left or bottom <= top:
                continue
            overview[top:bottom, left:right] = cv2.resize(
                cast(UInt8Array, tile), (right - left, bottom - top),
                interpolation=cv2.INTER_AREA)
        encoded, data = cv2.imencode(".jpg", overview, [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
        if not encoded:
            raise ValueError("the overview could not be written")
        return cast(UInt8Array, data).tobytes()


def _square_bounds(latitude_deg: float, longitude_deg: float,
                   side_m: float) -> tuple[float, float, float, float]:
    """South, west, north and east of a north-up square of ground, in degrees."""
    north_south_deg = side_m / 2.0 / METRES_PER_DEGREE
    east_west_deg = north_south_deg / math.cos(math.radians(latitude_deg))
    return (latitude_deg - north_south_deg, longitude_deg - east_west_deg,
            latitude_deg + north_south_deg, longitude_deg + east_west_deg)


def _jpeg(picture: UInt8Array) -> bytes:
    import cv2

    encoded, data = cv2.imencode(
        ".jpg", cv2.cvtColor(picture, cv2.COLOR_RGB2BGR), [cv2.IMWRITE_JPEG_QUALITY, JPEG_QUALITY])
    if not encoded:
        raise ValueError("the frame could not be written")
    return cast(UInt8Array, data).tobytes()


class Interface:
    """What the page asks for, answered from a folder of worlds."""

    def __init__(self, worlds: Path, web: Web) -> None:
        self.worlds = worlds
        self._web = web
        self._open: dict[str, OpenWorld] = {}
        self._opening = threading.Lock()
        self._creations: dict[str, Creation] = {}
        self.live_flight = LiveFlight()

    def world_names(self) -> list[str]:
        if not self.worlds.is_dir():
            return []
        return sorted(entry.name for entry in self.worlds.iterdir()
                      if (entry / WORLD_FILE).is_file() and WORLD_NAME.fullmatch(entry.name)
                      and not entry.name.endswith(BEING_CREATED_SUFFIX))

    def listed(self) -> dict[str, object]:
        return {"worlds": [{"name": name, "record": world_record(self.worlds / name)}
                           for name in self.world_names()]}

    def world(self, name: str) -> OpenWorld:
        if not WORLD_NAME.fullmatch(name) or name not in self.world_names():
            raise Refused(HTTPStatus.NOT_FOUND, f"there is no world {name}")
        with self._opening:
            if name not in self._open:
                try:
                    self._open[name] = OpenWorld(self.worlds / name)
                except (OSError, ValueError) as unreadable:
                    raise Refused(HTTPStatus.CONFLICT,
                                  f"world {name} cannot be drawn: {unreadable}") from unreadable
            return self._open[name]

    def create(self, route: str, settings: WorldSettings) -> str:
        """Start creating the world of a route's text with ``settings``; the creation's id."""
        identity = uuid.uuid4().hex
        uploads = self.worlds / UPLOADS_FOLDER / identity
        uploads.mkdir(parents=True)
        uploaded_route = uploads / UPLOADED_ROUTE_FILE
        uploaded_route.write_text(route, encoding="utf-8")
        creation = Creation(world_name(uploaded_route.read_bytes(), settings))
        self._creations[identity] = creation

        def said(what: str) -> None:
            creation.said = what

        def run() -> None:
            try:
                create_world(uploaded_route, settings, self.worlds, self._web, said=said)
                creation.state = CREATED
            except (ValueError, LookupError, OSError) as failure:
                creation.error = str(failure)
                creation.state = NOT_CREATED
            finally:
                shutil.rmtree(uploads, ignore_errors=True)

        threading.Thread(target=run, name=f"create-{creation.world}", daemon=True).start()
        return identity

    def create_like(self, name: str, look: Look) -> str:
        """Start creating a world like ``name``, over its route and ground, under ``look``."""
        world = self.world(name)
        return self.create((world.folder / ROUTE_FILE).read_text(encoding="utf-8"),
                           world.settings.with_look(look))

    def creation(self, identity: str) -> Creation:
        if identity not in self._creations:
            raise Refused(HTTPStatus.NOT_FOUND, "there is no such creation")
        return self._creations[identity]


def _number(asked: dict[str, list[str]], name: str, otherwise: float | None = None) -> float | None:
    if name not in asked:
        return otherwise
    try:
        value = float(asked[name][0])
    except ValueError as not_a_number:
        raise Refused(HTTPStatus.BAD_REQUEST, f"{name} is not a number") from not_a_number
    if not math.isfinite(value):
        raise Refused(HTTPStatus.BAD_REQUEST, f"{name} is not a number")
    return value


def _frame_side(asked: dict[str, list[str]], name: str, otherwise: int) -> int:
    side = int(cast(float, _number(asked, name, float(otherwise))))
    if not SMALLEST_FRAME_SIDE_PX <= side <= LARGEST_FRAME_SIDE_PX:
        raise Refused(HTTPStatus.BAD_REQUEST,
                      f"{name} is from {SMALLEST_FRAME_SIDE_PX} to {LARGEST_FRAME_SIDE_PX}")
    return side


def _pose_asked(world: OpenWorld, asked: dict[str, list[str]]) -> Pose:
    """The planned pose at the share of the route asked for, with whatever the page set in
    its place: another height, a turn off the planned heading, a roll, a pitch."""
    planned = world.flight.pose_at(cast(float, _number(asked, "along", 0.0)))
    return Pose(
        planned.latitude_deg, planned.longitude_deg,
        max(LOWEST_DRAWN_AGL_M, cast(float, _number(asked, "agl_m", planned.agl_m))),
        (planned.yaw_deg + cast(float, _number(asked, "turned_deg", 0.0))) % FULL_TURN_DEG,
        cast(float, _number(asked, "roll_deg", 0.0)),
        cast(float, _number(asked, "pitch_deg", 0.0)))


def _look_asked(world: OpenWorld, asked: dict[str, list[str]]) -> Look:
    """The world's look, or the look the page tries on it: the time, air and sensor
    settings, written as the settings file writes them."""
    if LOOK_ASKED not in asked:
        return world.settings.look
    try:
        return _look_of(json.loads(asked[LOOK_ASKED][0]))
    except ValueError as not_a_look:
        raise Refused(HTTPStatus.BAD_REQUEST, str(not_a_look)) from not_a_look


def _look_of(tried: object) -> Look:
    if not isinstance(tried, dict) or set(cast(dict[str, object], tried)) - LOOK_SECTIONS:
        raise ValueError("a look is its time, its air and its sensor")
    return WorldSettings.from_record(cast(dict[str, object], tried)).look


def _handler_of(interface: Interface, built_page: Path) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        @override
        def log_message(self, format: str, *args: object) -> None:
            """Requests are not written to the terminal the interface was started from."""

        def do_GET(self) -> None:
            self._answering(self._got)

        def do_POST(self) -> None:
            self._answering(self._posted)

        def _answering(self, answer: Callable[[], None]) -> None:
            try:
                answer()
            except Refused as refused:
                self._json(refused.status, {"error": str(refused)})
            except (ValueError, OSError) as failure:
                self._json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(failure)})

        def _got(self) -> None:
            address = urllib.parse.urlsplit(self.path)
            asked = urllib.parse.parse_qs(address.query)
            parts = [urllib.parse.unquote(part) for part in address.path.split("/") if part]
            if parts[:1] != ["api"]:
                file = _file_of_the_built_page(built_page, address.path)
                if file is None:
                    raise Refused(HTTPStatus.NOT_FOUND, "there is no such page")
                self._sent(HTTPStatus.OK, PAGE_FILE_KINDS.get(
                    file.suffix, ANY_OTHER_PAGE_FILE_KIND), file.read_bytes())
                return
            if parts == ["api", "settings"]:
                self._json(HTTPStatus.OK, WorldSettings().record())
            elif parts == ["api", "worlds"]:
                self._json(HTTPStatus.OK, interface.listed())
            elif len(parts) == 3 and parts[:2] == ["api", "worlds"]:
                self._json(HTTPStatus.OK, interface.world(parts[2]).described())
            elif len(parts) == 4 and parts[:2] == ["api", "worlds"] and parts[3] == "overview.jpg":
                self._sent(HTTPStatus.OK, "image/jpeg", interface.world(parts[2]).overview())
            elif len(parts) == 4 and parts[:2] == ["api", "worlds"] and parts[3] == "frame.jpg":
                self._frame(interface.world(parts[2]), asked)
            elif address.path == NEWEST_LIVE_FRAME_PATH:
                self._newest_live_frame(asked)
            elif len(parts) == 3 and parts[:2] == ["api", "creations"]:
                creation = interface.creation(parts[2])
                self._json(HTTPStatus.OK, {
                    "world": creation.world, "state": creation.state,
                    "said": creation.said, "error": creation.error})
            else:
                raise Refused(HTTPStatus.NOT_FOUND, "there is no such page")

        def _frame(self, world: OpenWorld, asked: dict[str, list[str]]) -> None:
            pose = _pose_asked(world, asked)
            look = _look_asked(world, asked)
            camera = world.settings.camera
            picture = world.frame(
                pose, _frame_side(asked, "width", camera.width_px),
                _frame_side(asked, "height", camera.height_px), look)
            launch = world.flight.track()[0]
            sun = None if look.time is None else Sun.over(*launch, look.time)
            self._sent(HTTPStatus.OK, JPEG_KIND, picture,
                       {POSE_HEADER: pose_on_the_wire(pose)}
                       | ({} if sun is None else {SUN_HEADER: sun.on_the_wire()}))

        def _newest_live_frame(self, asked: dict[str, list[str]]) -> None:
            held = _number(asked, "after")
            frame = interface.live_flight.frame_other_than(
                None if held is None else int(held),
                max(0.0, cast(float, _number(asked, "wait_s", 0.0))))
            if frame is None:
                self._sent(HTTPStatus.NO_CONTENT, JPEG_KIND, b"")
                return
            headers = {FRAME_NUMBER_HEADER: str(frame.number)}
            if frame.pose is not None:
                headers[POSE_HEADER] = pose_on_the_wire(frame.pose)
            if frame.world is not None:
                headers[WORLD_HEADER] = frame.world
            self._sent(HTTPStatus.OK, JPEG_KIND, frame.picture, headers)

        def _posted(self) -> None:
            path = urllib.parse.urlsplit(self.path).path
            parts = [urllib.parse.unquote(part) for part in path.split("/") if part]
            if path == LIVE_FRAMES_PATH:
                self._live_frame_taken()
            elif path == CREATIONS_PATH:
                self._creation_started()
            elif len(parts) == 4 and parts[:2] == ["api", "worlds"] and parts[3] == "creations":
                self._creation_like_started(parts[2])
            else:
                raise Refused(HTTPStatus.NOT_FOUND, "there is no such page")

        def _body(self, largest_bytes: int, too_large: str) -> bytes:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= largest_bytes:
                raise Refused(HTTPStatus.BAD_REQUEST, too_large)
            return self.rfile.read(length)

        def _live_frame_taken(self) -> None:
            if self.headers.get("Content-Type") != JPEG_KIND:
                raise Refused(HTTPStatus.BAD_REQUEST, "a frame is a JPEG picture")
            picture = self._body(LARGEST_FRAME_BYTES, "a frame is a JPEG picture of a camera's size")
            pose = self.headers.get(POSE_HEADER)
            try:
                interface.live_flight.take(
                    picture, None if pose is None else pose_off_the_wire(pose),
                    self.headers.get(WORLD_HEADER))
            except ValueError as not_a_frame:
                raise Refused(HTTPStatus.BAD_REQUEST, str(not_a_frame)) from not_a_frame
            self._sent(HTTPStatus.NO_CONTENT, JPEG_KIND, b"")

        def _creation_started(self) -> None:
            try:
                body = cast(dict[str, object], json.loads(self._body(
                    LARGEST_REQUEST_BYTES, "the route is too large")))
                route, settings = body["route"], WorldSettings.from_record(
                    body.get("settings", {}))
            except (ValueError, KeyError, TypeError) as unreadable:
                raise Refused(
                    HTTPStatus.BAD_REQUEST,
                    f"a world is created from a route and its settings: {unreadable}"
                ) from unreadable
            if not isinstance(route, str):
                raise Refused(HTTPStatus.BAD_REQUEST, "a route is the waypoints file's text")
            self._started(interface.create(route, settings))

        def _creation_like_started(self, name: str) -> None:
            try:
                body: object = json.loads(self._body(LARGEST_REQUEST_BYTES, "the look is too large"))
                if not isinstance(body, dict) or "look" not in body:
                    raise ValueError("a world like another is created under a look")
                look = _look_of(cast(dict[str, object], body)["look"])
            except ValueError as unreadable:
                raise Refused(HTTPStatus.BAD_REQUEST, str(unreadable)) from unreadable
            self._started(interface.create_like(name, look))

        def _started(self, identity: str) -> None:
            self._json(HTTPStatus.ACCEPTED, {
                "creation": identity, "world": interface.creation(identity).world})

        def _json(self, status: HTTPStatus, answer: object) -> None:
            self._sent(status, "application/json; charset=utf-8",
                       json.dumps(answer).encode("utf-8"))

        def _sent(self, status: HTTPStatus, kind: str, body: bytes,
                  headers: dict[str, str] | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            for name, value in (headers or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

    return Handler


class ServedInterface:
    """The interface listening on this machine until it is closed."""

    def __init__(self, worlds: Path, web: Web, port: int = DEFAULT_PORT,
                 built_page: Path | None = None) -> None:
        built_page = built_page or BUILT_PAGE_FOLDER
        if not (built_page / PAGE_ENTRY).is_file():
            raise PageNotBuilt(built_page)
        self.interface = Interface(worlds, web)
        self._server = ThreadingHTTPServer(
            (THIS_MACHINE, port), _handler_of(self.interface, built_page))
        self._server.daemon_threads = True
        self.port = int(self._server.server_address[1])
        self.address = f"http://{THIS_MACHINE}:{self.port}/"

    def serve_until_stopped(self) -> None:
        self._server.serve_forever()

    def close(self) -> None:
        self._server.shutdown()
        self._server.server_close()
