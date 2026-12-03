# Changelog

## 0.3.0 (2026-12-03)

- The ground a world holds comes from the camera, the route and the flight allowance alone:
  as far around the ground point the camera looks at as the frame's corners see.
  `flight.ground_around_the_view_m`, which set it by hand, is gone.
- `flight.above_plan_m` (50 m unless set) is how far above its planned height the aircraft
  may fly; a world holds the ground the camera sees from there too.
- Every world is named anew, since its settings record changed; downloads are reused.

## 0.2.1 (2026-12-03)

- The web interface's Look panel lays its sliders out two to a row, and one to a row when
  the panel is narrow.
- The web interface's Create a world form closes only on its Close button or its cross, not
  on a click beside it or Escape, so settings being written are not lost by accident.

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
