"""Unit tests for the real-source parsers and the shared scoring rules (no network, no database)."""
import types

import numpy as np
import pytest
import rasterio
from rasterio.transform import from_origin

from common.catalog import PARAM, grade, provenance, risk, score_update_sql
from etl.jobs import surface
from etl.jobs.vectors import _polygon
from etl.raster import derive_terrain, read_to_grid

GRID = types.SimpleNamespace(width=1260, height=1206)  # the common 1-arc-second city grid


def test_parse_chirps_nc(tmp_path):
    """IRI NetCDF -> ascending latitude, nodata clipped to 0."""
    from scipy.io import netcdf_file

    with netcdf_file(tmp_path / "c.nc", "w") as f:
        for dim, vals in (("T", [1.0, 2.0]), ("Y", [13.0, 12.95, 12.9]), ("X", [77.5, 77.55])):
            f.createDimension(dim, len(vals))
            f.createVariable(dim, "f8", (dim,))[:] = vals
        p = f.createVariable("prcp", "f4", ("T", "Y", "X"))
        p[:] = np.arange(12, dtype="float32").reshape(2, 3, 2)
        p[0, 0, 0] = -9999
    arr, lats, lons = surface.parse_chirps_nc((tmp_path / "c.nc").read_bytes())
    assert list(lats) == [12.9, 12.95, 13.0] and list(lons) == [77.5, 77.55]
    assert arr.shape == (2, 3, 2) and arr.min() == 0
    assert arr[1, 0, 0] == 10  # former last row (12.9) now first

def test_osm_multipolygon_with_hole():
    sq = lambda x0, y0, s: [{"lon": x0, "lat": y0}, {"lon": x0 + s, "lat": y0}, {"lon": x0 + s, "lat": y0 + s},
                            {"lon": x0, "lat": y0 + s}, {"lon": x0, "lat": y0}]
    rel = {"type": "relation", "members": [
        {"type": "way", "role": "outer", "geometry": sq(77.6, 12.9, 0.01)},
        {"type": "way", "role": "inner", "geometry": sq(77.603, 12.903, 0.002)},
    ]}
    poly = _polygon(rel)
    assert poly.area == pytest.approx(0.01**2 - 0.002**2)


def test_read_to_grid_reprojects(tmp_path):
    """A UTM raster is warped onto the lon/lat city grid; outside its footprint is NaN."""
    path = tmp_path / "utm.tif"
    with rasterio.open(path, "w", driver="GTiff", width=200, height=200, count=1, dtype="float32",
                       crs="EPSG:32643", transform=from_origin(770000, 1440000, 30, 30), nodata=-1) as ds:
        ds.write(np.full((200, 200), 5, "float32"), 1)
    a = read_to_grid(str(path), GRID)
    assert a.shape == (1206, 1260)
    assert np.nanmax(a) == pytest.approx(5) and np.isnan(a).mean() > 0.5


def test_terrain_on_tilted_plane():
    y, x = np.mgrid[0:300, 0:300]
    dem = 900 + 0.05 * x * 30.0  # 5% slope towards the east
    t = derive_terrain(dem.astype("float32"))
    assert np.median(t["slope"]) == pytest.approx(np.degrees(np.arctan(0.05 * 30 / 30.2)), rel=0.1)
    assert (t["hand"] >= 0).all() and t["acc"].max() > 100
    assert 170 <= t["vs30"].min() and t["vs30"].max() <= 900


def test_scoring_rules():
    p = PARAM["flood_sus"]
    assert risk(p.good, p) == 0 and risk(p.bad, p) == 100 and risk(50, p) == 50
    assert risk(1000, PARAM["rain_annual"]) is None  # informational
    assert grade(10) == ("A", "Very low") and grade(85) == ("E", "Very high")
    hand = PARAM["hand_m"]  # lower is worse
    assert risk(0.5, hand) == 100 and risk(10, hand) == 0
    assert "risk_overall" in score_update_sql()


def test_provenance_propagates():
    p = PARAM["flood_sus"]  # derived from dem, landcover, surface_water
    real = {"dem": "real", "landcover": "real", "surface_water": "real"}
    assert provenance(p, real) == "derived"
    assert provenance(p, real | {"landcover": "synthetic"}) == "synthetic"
    assert provenance(p, {"dem": "real"}) == "synthetic"  # missing input counts as synthetic
    assert provenance(PARAM["seismic_zone"], {}) == "synthetic"
    assert provenance(PARAM["seismic_zone"], {"seismic": "real"}) == "real"
