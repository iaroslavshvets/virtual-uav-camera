"""Imagery from a tile server: any server of Web Mercator map tiles, or a folder of them."""
from __future__ import annotations

from urllib.parse import urlsplit

from .map_tiles import MapTile
from .settings import ROWS_FROM_THE_NORTH, ROWS_FROM_THE_SOUTH, TILE_SERVER, TileServer
from .web import Web


class ServedTiles:
    """The map tiles a tile server serves, down to the largest zoom it holds."""

    provider = TILE_SERVER

    def __init__(self, server: TileServer, web: Web) -> None:
        self._server = server
        self._web = web

    def picture(self, tile: MapTile) -> bytes:
        return self._web.fetched(
            self._server.address.replace("{z}", str(tile.zoom)).replace("{x}", str(tile.x))
            .replace(ROWS_FROM_THE_SOUTH, str(2**tile.zoom - 1 - tile.y))
            .replace(ROWS_FROM_THE_NORTH, str(tile.y)))

    def holds_every_tile_of(self, north_west: MapTile, side_tiles: int) -> bool:
        return north_west.zoom <= self._server.largest_zoom

    def described(self) -> str:
        served_from = urlsplit(self._server.address)
        return f"from {served_from.netloc or served_from.path}"

    def record(self) -> dict[str, object]:
        return {"source": TILE_SERVER, "credit": self._server.credit,
                "address": self._server.address}
