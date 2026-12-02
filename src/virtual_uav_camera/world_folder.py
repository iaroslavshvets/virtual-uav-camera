"""How a world folder is laid out. ``tiles.csv`` lists square, north-up picture tiles by their
centre and the ground they cover, each a PNG beside it; ``terrain/`` holds elevation tiles;
``route.waypoints`` is the route the world was created for; and ``world.json`` says what the
world was created from and with."""
from __future__ import annotations

#: The zoom of the map tiles a world's own imagery is made of.
IMAGERY_ZOOM = 16
TILES_FILE = "tiles.csv"
WORLD_FILE = "world.json"
ROUTE_FILE = "route.waypoints"
TILE_INDEX_COLUMN = "tile_index"
FILENAME_COLUMN = "filename"
PREPARED_AGL_COLUMN = "agl_meters"
ZOOM_COLUMN = "zoom"
TILES_COLUMNS = (TILE_INDEX_COLUMN, FILENAME_COLUMN, "provider", "center_latitude",
                 "center_longitude", "covered_meters", "altitude_meters", ZOOM_COLUMN,
                 "image_size_px", PREPARED_AGL_COLUMN, "crop_meters")
BEING_CREATED_SUFFIX = ".being-created"
