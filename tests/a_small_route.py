"""A small route for the tests: launch, a first waypoint close by, and one leg east, flown
400 m above home, with settings for a camera that looks straight down across 80 degrees."""
from __future__ import annotations

from pathlib import Path

from virtual_uav_camera.settings import WorldSettings
from virtual_uav_camera.web import Web
from virtual_uav_camera.world import create_world

SETTINGS: dict[str, object] = {
    "camera": {"field_of_view_deg": 80},
    "flight": {"off_route_m": 250},
}
WAYPOINTS = "\n".join([
    "QGC WPL 110",
    "0\t1\t0\t16\t0\t0\t0\t0\t50.7800\t30.1000\t120.0\t1",
    "1\t0\t3\t16\t0\t0\t0\t0\t50.7800\t30.1040\t400.0\t1",
    "2\t0\t3\t16\t0\t0\t0\t0\t50.7800\t30.1400\t400.0\t1",
]) + "\n"


def a_small_world(folder: Path, web: Web, **changed: object) -> Path:
    """The small route's world, created in ``folder`` with its settings and any changed."""
    folder.mkdir(parents=True, exist_ok=True)
    route = folder / "route.waypoints"
    route.write_text(WAYPOINTS, encoding="utf-8")
    return create_world(
        route, WorldSettings.from_record(SETTINGS | changed), folder / "worlds", web).folder
