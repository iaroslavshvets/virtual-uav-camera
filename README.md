# virtual-uav-camera

A synthetic camera for simulated UAV flights. Give it a route (a waypoints file), and it
fetches dated aerial imagery and terrain of the ground along that route once, keeps them as a
**world**, and then draws the frame a camera hung under the aircraft would see from any pose:
one still frame at a time, live for a flight in progress, or as an MJPEG video stream that any
program reading a camera can open.

It is built for testing vision-based navigation in software-in-the-loop (SITL) simulation, where
the simulator knows where the aircraft truly is and something has to show the camera's view
of the ground from there.

- **Real ground, not a game world.** The pictures are real aerial imagery of the route's
  ground, draped over real terrain, seen through a pinhole camera of the field of view, tilt
  and frame size you set.
- **Your choice of imagery.** Esri World Imagery Wayback by default, or any tile server:
  another provider's, or your own imagery in a folder of map tiles.
- **Another day's picture.** By default a world draws an older release of the imagery than
  the current one, so a map built from today's imagery is not matched against the very picture
  it was built from.
- **Time of day, season, weather and sensor.** The sun at a chosen moment, the colour of the
  ground in a chosen season, haze, fog, rain and cloud, and the sensor's blur, noise and
  exposure are all settings of a world.
- **Any flight stack.** Poses arrive as lines of JSON over UDP or standard input, or are read
  straight from ArduPilot SITL over MAVLink.
- **Fetched once.** Downloads are kept, and a world asked for again with the same route and
  settings is the one already made.

## Contents

- [Install](#install)
- [Quick start](#quick-start)
- [Worlds](#worlds)
- [Settings](#settings)
- [Scenarios](#scenarios)
  - [Create a world](#create-a-world)
  - [Draw another provider's imagery, or your own](#draw-another-providers-imagery-or-your-own)
  - [Draw one frame](#draw-one-frame)
  - [Draw frames from Python](#draw-frames-from-python)
  - [A live camera in your own process](#a-live-camera-in-your-own-process)
  - [Serve a camera stream from poses over UDP or standard input](#serve-a-camera-stream-from-poses-over-udp-or-standard-input)
  - [Serve a camera stream for ArduPilot SITL over MAVLink](#serve-a-camera-stream-for-ardupilot-sitl-over-mavlink)
  - [Write the frames into a camera device on Linux](#write-the-frames-into-a-camera-device-on-linux)
  - [Use the camera on another machine](#use-the-camera-on-another-machine)
  - [The web interface](#the-web-interface)
  - [Watch a flight's camera live in the web interface](#watch-a-flights-camera-live-in-the-web-interface)
  - [Try a look, then keep it](#try-a-look-then-keep-it)
- [Downloads and reuse](#downloads-and-reuse)
- [Limits](#limits)
- [Data sources and their terms](#data-sources-and-their-terms)
- [Development](#development)
- [Releasing](#releasing)
- [License](#license)

## Install

Python 3.12 or newer.

```bash
pip install "virtual-uav-camera[mavlink]"
```

The `mavlink` extra brings pymavlink, which is needed only to read poses from a simulator over
MAVLink. Writing frames into a camera device also needs `ffmpeg` on the `PATH`.

## Quick start

```bash
virtual-uav-camera world --route route.waypoints --worlds worlds/
```

This fetches the ground along the route (a few minutes for a route of a few kilometres) and
prints the world's folder, `worlds/<name>`. Then draw a frame over the route:

```bash
virtual-uav-camera frame --world worlds/<name> \
    --latitude 50.78 --longitude 30.12 --agl-m 400 --yaw-deg 90 --output frame.png
```

Or open the web interface, fly along the route by hand, and change the look of the frame:

```bash
virtual-uav-camera interface --worlds worlds/
```

## Worlds

A world is everything the camera draws from, kept in a folder of its own:

| In the folder | What it is |
| --- | --- |
| `world.json` | What the world was created from and with: its name, the SHA-256 of its route and of its ground, its settings, and what the imagery, terrain and season turned out to be. |
| `route.waypoints` | A copy of the route the world was created for. |
| `tiles.csv` and the PNG pictures beside it | The ground's imagery: square, north-up tiles, each listed by its centre and the ground it covers. |
| `terrain/` | Elevation tiles of the ground. |

A world is created for a route and a set of [settings](#settings). Its folder's name is a
hash of the route file's bytes and of every setting, so the same route and settings always
name the same world. Asking for it again uses the world already there.

**Routes** are waypoints files in the QGC WPL 110 format, as QGroundControl, Mission Planner
and MAVProxy write them. The positions are flown in the file's order. The first row is home,
above sea level. Every other row's altitude is taken in the frame the row names: above sea
level, above home, or above the terrain. A jump back (`DO_JUMP`) is followed once, so the leg
that closes a loop is part of the route.

**The ground a world holds** is everything the camera's frame can see from wherever the
aircraft may fly. Around the ground point the camera looks at, at every place along the route,
it reaches the distance the aircraft may stray off the route, plus how far its view swings when
it rolls as far as it may, plus half the frame's diagonal at the slant the camera looks at the
ground. The swing and the frame are taken from the highest the aircraft may fly there: its
planned height and what it may fly above it. Nothing else decides it: not what the frames are
used for, nor any tool that reads them.
Where the route is planned low enough for the camera to see finer detail than the world's
imagery holds, the world also keeps sharper imagery and draws it from below that height.

## Settings

Settings are a JSON file. Every section and every setting may be left out, and then takes its
default. `virtual-uav-camera settings` prints them all with their defaults:

```json
{
  "camera": {
    "field_of_view_deg": 60.0,
    "tilt_down_from_horizontal_deg": 90.0,
    "tilt_azimuth_deg": 0.0,
    "roll_about_boresight_deg": 0.0,
    "width_px": 640,
    "height_px": 480
  },
  "flight": {
    "off_route_m": 300.0,
    "largest_roll_deg": 30.0,
    "above_plan_m": 50.0
  },
  "imagery": {
    "source": "esri_wayback",
    "release": "older_than_current"
  },
  "season": null,
  "time": null,
  "air": {
    "visibility_km": null,
    "fog": 0.0,
    "rain": 0.0,
    "cloud": 0.0
  },
  "sensor": {
    "blur_px": 0.0,
    "noise_std": 2.0,
    "exposure_jitter": 0.06,
    "exposure_gain": 1.0
  }
}
```

| Setting | Meaning |
| --- | --- |
| `camera.field_of_view_deg` | The camera's field of view across the shorter side of the frame. |
| `camera.tilt_down_from_horizontal_deg` | How far below the horizon the camera looks: 90 is straight down. |
| `camera.tilt_azimuth_deg` | The direction the camera is tilted toward, clockwise from the aircraft's nose. |
| `camera.roll_about_boresight_deg` | The camera turned about its own optical axis. |
| `camera.width_px`, `camera.height_px` | The frame's size. |
| `flight.off_route_m` | How far off its route the aircraft may fly. |
| `flight.largest_roll_deg` | The largest roll it flies with. |
| `flight.above_plan_m` | How far above its planned height it may fly. |
| `imagery.source` | Where the ground's pictures come from: `"esri_wayback"` (Esri World Imagery Wayback) or `"tile_server"` (any server of map tiles, or a folder of them). |
| `imagery.release` | For `esri_wayback`: which release to draw. `"older_than_current"` is the newest picture of the ground taken on another day than the current release's. The others are `"current"` and a release's number. |
| `imagery.address` | For `tile_server`: the tiles' address, naming the tile's `{z}`, `{x}` and `{y}`, or `{-y}` for rows counted from the south as TMS counts them. `https://`, `http://` or `file://`. |
| `imagery.credit` | For `tile_server`, and required: whom the imagery is credited to. A world records it. |
| `imagery.largest_zoom` | For `tile_server`: the finest zoom the server holds, 16 when left out. A world holds sharper imagery down to it. |
| `season` | A day, as `"2026-07-10"`: the ground is drawn in the colour it had near that day, from the clearest Sentinel-2 picture taken near it. The imagery's own colour when `null`. |
| `time` | A moment with its time zone, as `"2026-07-10T14:30:00+00:00"`: frames are lit by the sun as it stands then over the route's start. The imagery's own light when `null`. |
| `air.visibility_km` | How far one sees through haze. Clear air when `null`. |
| `air.fog`, `air.rain`, `air.cloud` | Each a share, from 0 (none) to 1 (all). |
| `sensor.blur_px` | A Gaussian blur of that width, in pixels of the frame. |
| `sensor.noise_std` | Noise of that many levels of the 8-bit picture. |
| `sensor.exposure_jitter` | How far the exposure drifts from frame to frame, as a share of itself. |
| `sensor.exposure_gain` | A gain on the exposure. |

The camera, flight, imagery and season decide the ground's pictures. The time, air
and sensor are the world's **look**. Worlds that differ only in their look share their
ground's pictures (hard links where the file system allows), so a second look of a route
costs no download and little disk.

Settings are fixed when a world is created. To draw the same ground under another look,
create another world: it is quick, because the ground is shared.

## Scenarios

### Create a world

```bash
virtual-uav-camera settings > settings.json   # edit what you need
virtual-uav-camera world --route route.waypoints --settings settings.json --worlds worlds/
```

It prints what it is doing, then the world's folder and what the imagery turned out to be:
the release, the days its pictures were taken, any sharper imagery, and the season's day. From
Python:

```python
from pathlib import Path
from virtual_uav_camera import (
    KeptDownloads, TheInternet, WorldSettings, create_world, default_downloads_folder)

settings = WorldSettings.read(Path("settings.json"))          # or WorldSettings() for the defaults
web = KeptDownloads(TheInternet(), default_downloads_folder())
created = create_world(Path("route.waypoints"), settings, Path("worlds"), web, said=print)
print(created.folder, "made before" if created.reused else "created")
```

### Draw another provider's imagery, or your own

Any server of Web Mercator map tiles 256 pixels a side can be a world's imagery:

```json
{
  "imagery": {
    "source": "tile_server",
    "address": "https://tiles.example.com/imagery/{z}/{x}/{y}.jpg",
    "credit": "Example Imagery Ltd.",
    "largest_zoom": 19
  }
}
```

The provider's terms apply, as Esri's do to its imagery. The `credit` is required, and
`world.json` records it beside the imagery. A world's own imagery is drawn at zoom 16, and
the world keeps sharper imagery down to `largest_zoom` wherever the route is low enough for
its camera to see it.

Your own imagery, such as an orthophoto of the route's ground, works the same way from a
folder of map tiles. GDAL cuts one from a GeoTIFF:

```bash
gdal2tiles.py --xyz --zoom=16-19 orthophoto.tif tiles/
```

```json
{
  "imagery": {
    "source": "tile_server",
    "address": "file:///home/me/tiles/{z}/{x}/{y}.png",
    "credit": "Our own survey",
    "largest_zoom": 19
  }
}
```

Without `--xyz`, gdal2tiles counts rows from the south: write `{-y}` in the address instead of
`{y}`. The address is part of the world's settings, so it is written into `world.json` and
names the world. A key in the address goes with it, so keep worlds made that way to yourself.

### Draw one frame

```bash
virtual-uav-camera frame --world worlds/<name> \
    --latitude 50.78 --longitude 30.12 --agl-m 400 \
    --yaw-deg 90 --roll-deg 10 --pitch-deg -2 --output frame.png
```

The pose is the aircraft's: its position, its height above the ground under it, and its
heading (from north), roll (right wing down) and pitch (nose up).

### Draw frames from Python

```python
from pathlib import Path
from virtual_uav_camera import Pose, camera_over

camera = camera_over(Path("worlds/<name>"))
rgb = camera.frame(Pose(latitude_deg=50.78, longitude_deg=30.12, agl_m=400.0, yaw_deg=90.0))
# rgb is a numpy array, height × width × 3, uint8, in RGB order
```

`camera_over` also takes another `look` to draw the same world under, another frame size,
and a `seed` for the sensor's noise.

### A live camera in your own process

`LiveCamera` follows the newest pose that arrived and draws frames as fast as it can, each
with the pose it was drawn from and the moment that pose was true:

```python
from pathlib import Path
from virtual_uav_camera import LiveCamera, NewestPose, Pose

poses = NewestPose()
frames = LiveCamera.over(Path("worlds/<name>")).following(poses, pose_timeout_s=1.0)

poses.arrived(Pose(50.78, 30.12, 400.0, 90.0), arrived_s=12.5)   # from your simulator
exposed = frames.read()     # an ExposedFrame (.rgb, .pose, .exposed_s), or None before any pose
frames.close()
```

Anything with a `latitude_deg`, `longitude_deg`, `agl_m`, `yaw_deg`, `roll_deg` and
`pitch_deg` is a pose, so your simulator's own state object can be handed in as it is.

### Serve a camera stream from poses over UDP or standard input

```bash
virtual-uav-camera camera --world worlds/<name> --poses udp://127.0.0.1:8771
```

The camera is served as MJPEG at `http://127.0.0.1:8770/camera.mjpg`, which OpenCV, ffmpeg,
VLC, GStreamer and browsers open as a camera. Send it one JSON object a line, one line per
datagram:

```json
{"latitude_deg": 50.78, "longitude_deg": 30.12, "agl_m": 400, "yaw_deg": 90, "roll_deg": 5, "pitch_deg": 0, "t": 12.5}
```

The height is `agl_m` above the ground, or `altitude_msl_m` above sea level, which is taken
above the world's terrain. Roll and pitch are level flight when left out. `t` is the moment
the pose was true on your clock, in seconds. A line without it is stamped when it is read.
Each part of the stream carries the pose it was drawn from in an `X-Camera-Pose` header, and
that moment in `X-Camera-Exposed`.

`--poses -` reads the lines from standard input instead, so any program can pipe poses in:

```bash
my-simulator | virtual-uav-camera camera --world worlds/<name> --poses -
```

Reading the stream from Python:

```python
import cv2

stream = cv2.VideoCapture("http://127.0.0.1:8770/camera.mjpg")
ok, bgr = stream.read()
```

### Serve a camera stream for ArduPilot SITL over MAVLink

```bash
virtual-uav-camera camera --world worlds/<name> --poses mavlink:tcp:127.0.0.1:5763
```

The camera reads `SIM_STATE`, the true pose ArduPilot's SITL reports of the simulated
aircraft, never the flight controller's own estimate. A camera shows where the aircraft is,
not where it thinks it is. Whatever follows `mavlink:` is a link as pymavlink names one
(`tcp:HOST:PORT`, `udpin:0.0.0.0:14551`, …). The world needs its terrain for this, because
`SIM_STATE` gives a height above sea level. Fly the SITL mission from the same waypoints
file, with SITL's home at the route's start.

### Write the frames into a camera device on Linux

A program that only opens camera devices can read the frames from a loopback device
(`v4l2loopback`):

```bash
sudo modprobe v4l2loopback video_nr=10 card_label="virtual-uav-camera" exclusive_caps=1
virtual-uav-camera camera --world worlds/<name> --poses mavlink:tcp:127.0.0.1:5763 --device /dev/video10
```

ffmpeg copies the frames into the device as the JPEG pictures they are, while the MJPEG
stream is served too.

### Use the camera on another machine

The stream is served on this machine only unless `--host` says otherwise. Either serve it on
every address:

```bash
virtual-uav-camera camera --world worlds/<name> --host 0.0.0.0
```

or keep it local and reach it through SSH from the other machine:

```bash
ssh -N -L 8770:127.0.0.1:8770 simulator-host
```

The stream is then `http://127.0.0.1:8770/camera.mjpg` there. SSH forwards TCP only, so for
poses sent from elsewhere over UDP serve `--poses udp://0.0.0.0:8771`, or pipe them through
SSH into `--poses -`.

### The web interface

```bash
virtual-uav-camera interface --worlds worlds/
```

It opens on `http://127.0.0.1:8765/` and shows:

- every world in the folder;
- the frame the camera draws as the aircraft flies along the route, at a height and attitude
  you set;
- a map of the world's imagery with the route on it, where a click moves the aircraft;
- what the world holds: where its imagery came from and whom it is credited to, Esri's
  release and the days its pictures were taken, any sharper imagery, the season, the camera
  and the flight allowance.

**Create a world** takes a route file and every setting in a form, and shows how the creation
goes.

### Watch a flight's camera live in the web interface

Start the interface, then serve the camera with `--live-view` pointing at it:

```bash
virtual-uav-camera interface --worlds worlds/
virtual-uav-camera camera --world worlds/<name> --poses mavlink:tcp:127.0.0.1:5763 \
    --live-view http://127.0.0.1:8765
```

The interface's **Live flight** view shows each frame as it is drawn, with its pose and, for a
world in the interface's folder, the map. The camera never waits for the page. When the page
is slow, frames are dropped rather than delayed. From Python, `LiveViewOnThePage` shows any
frames you draw.

### Try a look, then keep it

In the web interface the **Look** panel tries another time of day, haze, fog, cloud, rain,
blur, noise and exposure on the frame without changing the world. **New world with this
look** creates a world over the same route and ground under the look you tried. It shares
the ground, so it takes seconds.

## Downloads and reuse

- **Downloads are kept** in `~/.cache/virtual-uav-camera/downloads` (under `$XDG_CACHE_HOME`
  when it is set), one file per address, named by the address's SHA-256. Another world over
  the same ground fetches nothing again. `--downloads` names another folder.
- **Worlds are named by their route and settings.** Creating a world that exists is
  immediate, and says so.
- **Worlds that differ only in their look share their ground's pictures**, by hard link.

Delete the downloads folder whenever you like. Worlds already created do not need it.

## Limits

- **Coverage.** The camera sees real pictures only of the ground the world holds, around its
  route. Beyond it the frame carries on with a blurred guess at the ground's colours, which
  no one should mistake for imagery.
- **The ground is flat imagery on terrain.** Buildings and trees are pictures on the ground,
  without height. The light of `time` dims and colours the picture, but no shadows are
  drawn, and the imagery's own shadows stay where its picture had them.
- **The sun stands still.** It is where it stood over the route's start at the world's
  `time`, for every frame.
- **Fog, rain and cloud are controllable knobs**, not a calibrated model of the atmosphere.
  Haze is drawn along each pixel's ray.
- **The season is a colour.** It comes from Sentinel-2's 10 m pictures, so it changes the
  colour of fields and forests, not the detail of the imagery: leaves do not fall off trees.
- **Imagery dates vary.** A release's pictures of different places were taken on different
  days, which `world.json` lists.
- **One camera per world.** A world is created for one camera mount, frame size and flight
  allowance.
- **A tile server covers the whole ground.** It must hold every map tile of the ground a world
  holds, at zoom 16 and at each sharper zoom down to `largest_zoom`. A tile it lacks stops
  the creation.

## Data sources and their terms

A world is made from these sources. Each user downloads them to their own machine, and the
library ships none of their data. Their terms apply to your use of what you download, also
once the library has redrawn it into frames. Read them before you use the library, and above
all before you share or publish worlds or frames:

| Source | Used for | Terms |
| --- | --- | --- |
| [Esri World Imagery Wayback](https://livingatlas.arcgis.com/wayback/) | The ground's imagery, unless the settings name a tile server | Esri's World Imagery layers are licensed under the [Esri Master License Agreement](https://www.esri.com/en-us/legal/terms/full-master-agreement). Their item notes say the layer "is not intended to be used to export tiles for offline". Credit: Esri, Vantor, Earthstar Geographics, and the GIS User Community. |
| [Terrain Tiles on AWS](https://registry.opendata.aws/terrain-tiles/) (Terrarium) | The terrain | Open data with per-source attribution, listed in [Tilezen's attribution](https://github.com/tilezen/joerd/blob/master/docs/attribution.md). |
| [Sentinel-2 L2A COGs on AWS](https://registry.opendata.aws/sentinel-2-l2a-cogs/), found through Element 84's Earth Search | The season's colour | Copernicus Sentinel data are free and open under the [Sentinel Data Legal Notice](https://sentinels.copernicus.eu/documents/247904/690755/Sentinel_Data_Legal_Notice). Credit: "Contains modified Copernicus Sentinel data [year]". |

A tile server's imagery is under its provider's terms, or yours for imagery of your own.

`NOTICE` repeats these credits.

## Development

```bash
python3.12 -m venv .venv
.venv/bin/pip install -e . --group dev
.venv/bin/ruff check .
.venv/bin/pyright
.venv/bin/pytest
```

The tests never reach the internet. They run against a pretend web.

The web interface's page is a React app in `page/`. It builds into
`src/virtual_uav_camera/page/`, which is not kept in git:

```bash
cd page
npm ci
npm run typecheck
npm test
npm run build
```

`virtual-uav-camera interface` says so when the page was never built. `npm run dev` serves
the page with hot reload, and sends its `/api` requests to an interface running beside it on
port 8765.

## Releasing

1. Set `version` in `pyproject.toml` and add the release to `CHANGELOG.md`.
2. Tag the commit `v<version>` and push the tag.

The release workflow builds the page, then the sdist and wheel. It checks that the tag
matches the version, publishes to PyPI through trusted publishing, and makes a GitHub release
with the distributions. PyPI needs the project's trusted publisher set up once, for this
repository's `release.yml` workflow and its `pypi` environment.

## License

Apache License 2.0: see [LICENSE](LICENSE) and [NOTICE](NOTICE).
