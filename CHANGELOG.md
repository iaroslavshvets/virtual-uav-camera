# Changelog

## 0.2.0 (2026-12-03)

- `flight.ground_around_the_view_m` sets how far around the ground point the camera looks at
  a world holds ground, in place of as far as the frame's corners see. Every world is named
  anew, since its settings record names the new setting; downloads are reused.

## 0.1.0 (2026-12-03)

The first release.

- Worlds created from a QGC WPL 110 route and a settings file: dated Esri World Imagery
  Wayback imagery, Terrarium terrain, and sharper imagery where the route is planned low.
- Imagery from any tile server or a folder of map tiles in place of Esri's, with its credit
  recorded in the world.
- Settings for the camera mount and frame, the flight allowance, the imagery release, the
  season (from Sentinel-2), the time of day, the air and the sensor.
- Downloads kept between worlds; worlds named by their route and settings and reused; worlds
  that differ only in their look share their ground.
- Frames drawn from Python, from the command line, live for a flight, or served as MJPEG
  from poses over UDP, standard input or ArduPilot SITL's MAVLink `SIM_STATE`, and written
  into a Linux loopback camera device.
- A web interface to create worlds, fly a route by hand, try a look and keep it, and watch a
  flight's camera live.
