"""Ground imagery: where a world's pictures of the ground come from. Every source serves
Web Mercator map tiles 256 pixels a side; a world chooses its source by its settings."""
from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from .dated_imagery import Place, WaybackRelease
from .map_tiles import MapTile
from .settings import EsriWayback, Imagery
from .tile_server import ServedTiles
from .web import Web


class GroundImagery(Protocol):
    """The picture of the ground a world draws: its map tiles, whether it holds a block of
    them at a finer zoom, and what a world says of it."""

    @property
    def provider(self) -> str: ...

    def picture(self, tile: MapTile) -> bytes: ...

    def holds_every_tile_of(self, north_west: MapTile, side_tiles: int) -> bool: ...

    def described(self) -> str:
        """Where the tiles come from, as a creation says it."""
        ...

    def record(self) -> dict[str, object]:
        """What a world says of its imagery: its source, its credit and the source's own
        facts."""
        ...


def ground_imagery(imagery: Imagery, web: Web, places: Sequence[Place]) -> GroundImagery:
    """The imagery the settings name, chosen for the places along a world's ground."""
    if isinstance(imagery, EsriWayback):
        return WaybackRelease(imagery, web, places)
    return ServedTiles(imagery, web)
