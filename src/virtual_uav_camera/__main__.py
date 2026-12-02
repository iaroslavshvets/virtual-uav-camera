"""The command line.

    virtual-uav-camera settings > settings.json
    virtual-uav-camera world --route route.waypoints [--settings settings.json] --worlds worlds/
    virtual-uav-camera frame --world worlds/<name> --latitude 50.78 --longitude 30.12 \\
        --agl-m 400 --output frame.png
    virtual-uav-camera camera --world worlds/<name> [--poses mavlink:tcp:127.0.0.1:5763]
    virtual-uav-camera interface --worlds worlds/
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .downloads import KeptDownloads, default_downloads_folder
from .drawing import camera_over
from .interface import DEFAULT_PORT, ServedInterface
from .pose import Pose
from .served_camera import DEFAULT_PORT as DEFAULT_CAMERA_PORT
from .served_camera import (
    DEFAULT_POSES_AT,
    POSES_OVER_MAVLINK,
    STANDARD_INPUT,
    THIS_MACHINE,
    served_camera_over,
)
from .settings import WorldSettings
from .web import TheInternet, Web
from .world import CreatedWorld, ImageryRecord, create_world

PROGRAM = "virtual-uav-camera"
DONE = 0
NOT_DONE = 1


def main(argv: list[str] | None = None, web: Web | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog=PROGRAM,
        description="A camera for simulated UAV flights, drawn from dated aerial imagery and "
                    "terrain of the ground along a route.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("settings", help="write every world setting with its default, as JSON")
    world = commands.add_parser("world", help="create the world of a route")
    world.add_argument("--route", type=Path, required=True,
                       help="the route's waypoints file (QGC WPL 110)")
    world.add_argument("--settings", type=Path,
                       help="the world's settings (JSON); every setting's default when left out")
    world.add_argument("--worlds", type=Path, required=True,
                       help="the folder worlds are kept in, one folder each")
    _downloads_argument(world)
    frame = commands.add_parser("frame", help="draw the frame a world's camera sees from a pose")
    frame.add_argument("--world", type=Path, required=True, help="the world to draw")
    frame.add_argument("--latitude", type=float, required=True, help="degrees")
    frame.add_argument("--longitude", type=float, required=True, help="degrees")
    frame.add_argument("--agl-m", type=float, required=True,
                       help="the aircraft's height above the ground under it")
    frame.add_argument("--yaw-deg", type=float, default=0.0, help="heading, from north")
    frame.add_argument("--roll-deg", type=float, default=0.0, help="right wing down")
    frame.add_argument("--pitch-deg", type=float, default=0.0, help="nose up")
    frame.add_argument("--output", type=Path, required=True, help="the picture file to write")
    camera = commands.add_parser(
        "camera", help="serve the camera of a flight in progress as a video stream")
    camera.add_argument("--world", type=Path, required=True, help="the world to draw")
    camera.add_argument("--poses", default=DEFAULT_POSES_AT,
                        help="where the flight's poses are said, a JSON object a line: "
                             f"udp://HOST:PORT, or {STANDARD_INPUT} for standard input; or "
                             f"{POSES_OVER_MAVLINK}ENDPOINT to read a simulated aircraft's "
                             "true pose over MAVLink, as pymavlink names a link")
    camera.add_argument("--host", default=THIS_MACHINE,
                        help="the address the stream is served at; this machine only when "
                             "left out")
    camera.add_argument("--port", type=int, default=DEFAULT_CAMERA_PORT)
    camera.add_argument("--device",
                        help="a loopback camera device on this machine to write the frames "
                             "into as well, /dev/video10 for one; needs ffmpeg")
    camera.add_argument("--live-view",
                        help="the web address of an interface to show the frames on as well, "
                             f"http://127.0.0.1:{DEFAULT_PORT} for one started here")
    interface = commands.add_parser(
        "interface", help="serve the web interface to a browser on this machine")
    interface.add_argument("--worlds", type=Path, required=True,
                           help="the folder worlds are kept in, one folder each")
    interface.add_argument("--port", type=int, default=DEFAULT_PORT)
    _downloads_argument(interface)
    asked = parser.parse_args(argv)
    try:
        if asked.command == "settings":
            print(json.dumps(WorldSettings().record(), indent=2))
            return DONE
        if asked.command == "frame":
            return _frame_drawn(asked)
        if asked.command == "camera":
            return _camera_served(asked)
        kept = KeptDownloads(web or TheInternet(), asked.downloads)
        if asked.command == "interface":
            return _interface_served(asked, kept)
        return _world_created(asked, kept)
    except (ValueError, LookupError, OSError) as refusal:
        print(f"{PROGRAM}: {refusal}", file=sys.stderr)
        return NOT_DONE


def _downloads_argument(command: argparse.ArgumentParser) -> None:
    command.add_argument("--downloads", type=Path, default=default_downloads_folder(),
                         help="the folder downloads are kept in for the next world; "
                              f"{default_downloads_folder()} when left out")


def _world_created(asked: argparse.Namespace, web: Web) -> int:
    settings = WorldSettings() if asked.settings is None else WorldSettings.read(asked.settings)
    created = create_world(asked.route, settings, asked.worlds, web, said=print)
    print(_what_was_made(created))
    return DONE


def _what_was_made(created: CreatedWorld) -> str:
    if created.reused:
        return f"{created.folder}: this world was made before"
    imagery, season = created.imagery, created.season
    sharper = imagery["sharper"]
    return (f"created {created.folder}: {imagery['tiles']} imagery tiles "
            + _where_the_imagery_came_from(imagery) + "; "
            + ("no sharper imagery, where a frame is finer than the world's own or the "
               "imagery holds none" if not sharper else
               "sharper imagery where a frame is finer: " + ", ".join(
                   f"{level['tiles']} tiles of zoom {level['zoom']} below "
                   f"{level['seen_from_below_agl_m']:.0f} m" for level in sharper))
            + ("" if season is None else
               f"; in the colour of {season['taken']}, {season['hidden_share']:.1%} of the "
               "ground hidden by cloud"))


def _where_the_imagery_came_from(imagery: ImageryRecord) -> str:
    if "release" not in imagery:
        return f"from {imagery.get('address')}, credited to {imagery['credit']}"
    taken = ", ".join(imagery.get("taken", [])) or "on a day the release does not state"
    now_taken = (", ".join(imagery.get("current_picture_taken", []))
                 or "on a day it does not state")
    return (f"taken {taken}, from the release published {imagery.get('published')} "
            f"(number {imagery['release']}); the current picture was taken {now_taken}")


def _interface_served(asked: argparse.Namespace, web: Web) -> int:
    asked.worlds.mkdir(parents=True, exist_ok=True)
    served = ServedInterface(asked.worlds, web, asked.port)
    print(f"the interface is at {served.address} (Ctrl-C stops it)", flush=True)
    try:
        served.serve_until_stopped()
    except KeyboardInterrupt:
        served.close()
    return DONE


def _camera_served(asked: argparse.Namespace) -> int:
    served = served_camera_over(
        asked.world, poses_at=asked.poses, host=asked.host, port=asked.port,
        device=asked.device, live_view=asked.live_view)
    print(f"the camera of {asked.world} is at {served.address}"
          + ("" if asked.device is None else f" and on {asked.device}")
          + ("" if asked.live_view is None else f", shown on {asked.live_view}")
          + f", following the poses said at {served.poses_at} (Ctrl-C stops it)", flush=True)
    try:
        served.serve_until_stopped()
    except KeyboardInterrupt:
        served.close()
    return DONE


def _frame_drawn(asked: argparse.Namespace) -> int:
    import cv2

    camera = camera_over(asked.world)
    picture = camera.frame(Pose(asked.latitude, asked.longitude, asked.agl_m, asked.yaw_deg,
                                asked.roll_deg, asked.pitch_deg))
    if not cv2.imwrite(str(asked.output), cv2.cvtColor(picture, cv2.COLOR_RGB2BGR)):
        raise OSError(f"{asked.output} could not be written")
    print(f"drew {asked.output}: {camera.width_px} by {camera.height_px} pixels")
    return DONE


if __name__ == "__main__":
    raise SystemExit(main())
