"""Places on the Earth as a UTM zone lays them flat, which is how Sentinel-2's pictures are
georeferenced. The expected figures are PROJ's."""
from __future__ import annotations

import numpy as np
import pytest

from virtual_uav_camera.utm import UtmZone

WITHIN_M = 0.01


@pytest.mark.parametrize(("epsg", "latitude_deg", "longitude_deg", "easting_m", "northing_m"), [
    (32635, 50.78, 30.11, 719236.322, 5629972.209),
    (32636, 50.78, 30.11, 296269.624, 5629342.641),
    (32734, -33.9, 18.4, 259583.222, 6245888.045),
    (32610, 37.77, -122.42, 551081.300, 4180454.903),
    (32631, 0.5, 0.5, 221734.222, 55318.040),
])
def test_a_place_lies_where_its_zone_puts_it(
        epsg: int, latitude_deg: float, longitude_deg: float,
        easting_m: float, northing_m: float) -> None:
    eastings_m, northings_m = UtmZone.of_epsg(epsg).eastings_and_northings_m(
        np.array([latitude_deg]), np.array([longitude_deg]))

    assert eastings_m[0] == pytest.approx(easting_m, abs=WITHIN_M)
    assert northings_m[0] == pytest.approx(northing_m, abs=WITHIN_M)


def test_many_places_are_laid_flat_at_once() -> None:
    latitudes_deg = np.array([[50.78, 50.79], [50.80, 50.81]])
    longitudes_deg = np.full((2, 2), 30.11)

    eastings_m, northings_m = UtmZone.of_epsg(32635).eastings_and_northings_m(
        latitudes_deg, longitudes_deg)

    assert eastings_m.shape == northings_m.shape == (2, 2)
    assert np.all(np.diff(northings_m.ravel()) > 1000.0)


def test_a_zone_is_told_by_its_number_and_its_hemisphere() -> None:
    assert UtmZone.of_epsg(32635) == UtmZone(35, northern=True)
    assert UtmZone.of_epsg(32734) == UtmZone(34, northern=False)


@pytest.mark.parametrize("epsg", [4326, 3857, 32600, 32661, 32761])
def test_a_projection_that_is_no_utm_zone_is_refused(epsg: int) -> None:
    with pytest.raises(ValueError, match="UTM"):
        UtmZone.of_epsg(epsg)
