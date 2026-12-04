"""Load the frozen Bengaluru extracts through the shared grid."""
import json

import numpy as np
from rasterio.enums import Resampling

from common.catalog import CITY
from ..config import INPUT_DIR
from ..raster import read_to_grid


def seismic_real(ctx):
    source = json.loads((INPUT_DIR / "seismic.json").read_text(encoding="utf-8"))
    if source["bbox"] != CITY["bbox"] or source["zone"] not in (2, 3, 4, 5):
        raise ValueError("The NCS extract does not match the configured study extent")
    return ctx.cells(seismic_zone=np.full(ctx.grid.n, source["zone"])), "Published NCS regional zoning, IS 1893 (Part 1):2016"


def groundwater_model(ctx):
    grid = read_to_grid(str(INPUT_DIR / "rasters" / "groundwater.tif"), ctx.grid, Resampling.nearest)
    grid[grid < 0] = np.nan
    return ctx.cells(gw_depth=ctx.grid.agg(grid)), "Global water-table model ensemble released 2023-11-28"


def landslide_real(ctx):
    grid = read_to_grid(str(INPUT_DIR / "rasters" / "landslide.tif"), ctx.grid, Resampling.nearest)
    grid[~np.isin(grid, [1, 2, 3, 4, 5])] = np.nan
    return ctx.cells(landslide_sus=ctx.grid.agg(grid, "max")), "NASA GSFC 2017, native 30 arcsecond ordinal classes"


def population_census(ctx):
    with (INPUT_DIR / "gba-wards.geojson").open(encoding="utf-8") as stream:
        features = json.load(stream)["features"]
    counts = {int(p["corporation_id"]) * 1000 + int(p["ward_no"]): int(p["population"])
              for p in (feature["properties"] for feature in features)}
    areas = ctx.conn.execute("SELECT id, ST_Area(geom::geography) / 1e6 FROM wards").fetchall()
    by_ward = {ward: counts[ward] / area for ward, area in areas if ward in counts and area > 0}
    wards = ctx.conn.execute("SELECT ward_id FROM grid ORDER BY h3").fetchall()
    values = np.array([by_ward.get(row[0], np.nan) for row in wards])
    return ctx.cells(pop_density=values), "2011 GBA ward census totals divided by published ward area"
