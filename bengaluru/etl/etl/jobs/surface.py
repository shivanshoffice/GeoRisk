"""Land cover, surface-water history, rainfall, soil and population."""
import io
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import date

import h3
import numpy as np
import rasterio
import requests
from rasterio.enums import Resampling
from rasterio.windows import from_bounds
from scipy.interpolate import RegularGridInterpolator
from scipy.io import netcdf_file
from scipy.ndimage import distance_transform_edt

from common.catalog import CITY

from ..config import CACHE, HTTP_TIMEOUT, USER_AGENT
from ..grid import M_PER_DEG_LAT, M_PER_DEG_LON
from ..raster import block_mean, burn, grf, read_to_grid
from ..world import LAKES, LOST_LAKES, PARKS, VALLEYS
from ..grid import circle
from ..xp import cpu, gpu, xp

W, S, E, N = CITY["bbox"]

# ---------------------------------------------------------------- land cover
WORLDCOVER = "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map/ESA_WorldCover_10m_2021_v200_N12E075_Map.tif"


def _landcover(ctx, built, tree, water, msg):
    ctx.save(built=built, tree=tree, water=water)
    g = ctx.grid
    return ctx.cells(built_pct=g.agg(built) * 100, tree_pct=g.agg(tree) * 100), msg


def landcover_real(ctx):
    cls = read_to_grid(WORLDCOVER, ctx.grid, Resampling.nearest, factor=3)
    if np.isnan(cls).mean() > 0.01:
        raise ValueError("WorldCover tile incomplete")
    frac = lambda code: block_mean((cls == code).astype("float32"), 3)  # 10 m classes -> 30 m fractions
    return _landcover(ctx, frac(50), frac(10), frac(80), "ESA WorldCover 2021 v200")


def landcover_synth(ctx):
    g, rng = ctx.grid, ctx.rng
    X, Y = g.mesh()
    cx, cy = CITY["center"]
    r = np.hypot((X - cx) * M_PER_DEG_LON, (Y - cy) * M_PER_DEG_LAT)
    shape = (g.height, g.width)
    water = burn([circle(lon, lat, rad) for _, lon, lat, rad in LAKES], g)
    parks = sum(np.exp(-((np.hypot((X - lon) * M_PER_DEG_LON, (Y - lat) * M_PER_DEG_LAT) / rad) ** 2)) for lon, lat, rad in PARKS)
    built = np.clip(0.97 - 0.55 * (r / 15000) ** 1.6 + cpu(grf(shape, 25, rng, 0.12)), 0, 1)
    tree = np.clip(0.7 * parks + 0.22 * (1 - built) + cpu(grf(shape, 10, rng, 0.05)), 0, 1)
    built = np.minimum(built, 1 - tree) * (1 - water)
    tree = tree * (1 - water)
    return _landcover(ctx, built, tree, water, "Synthetic urban-density model with real lake and park locations.")


# ------------------------------------------------------------- surface water
JRC = "https://storage.googleapis.com/global-surface-water/downloads2021/{b}/{b}_70E_20Nv1_4_2021.tif"


def _water(ctx, occ, lost, msg):
    ctx.save(occ=occ, lost=lost)
    g = ctx.grid
    return ctx.cells(_occ=g.agg(occ), _lost=g.agg(lost)), msg


def water_real(ctx):
    occ = read_to_grid(JRC.format(b="occurrence"), ctx.grid, Resampling.nearest)
    trn = read_to_grid(JRC.format(b="transitions"), ctx.grid, Resampling.nearest)
    if np.isnan(occ).mean() > 0.5:
        raise ValueError("JRC tile empty")
    occ = np.where((occ >= 0) & (occ <= 100), occ, 0)
    lost = np.isin(trn, (3, 6)).astype("float32")  # 3 = lost permanent, 6 = lost seasonal
    return _water(ctx, occ, lost, "JRC GSW v1.4 occurrence + transitions (1984–2021)")


def water_synth(ctx):
    g, rng = ctx.grid, ctx.rng
    occ = 100 * burn([circle(lon, lat, r) for _, lon, lat, r in LAKES], g)
    occ = np.maximum(occ, 40 * burn([circle(lon, lat, r * 1.15) for _, lon, lat, r in LAKES], g))
    hand = ctx.raster("hand", 10.0)
    rows, cols = np.where((hand < 1.5) & (ctx.raster("built") > 0.5))
    pick = rng.choice(len(rows), size=min(40, len(rows)), replace=False) if len(rows) else []
    lons, lats = g.axes()
    patches = [circle(lons[cols[i]], lats[rows[i]], rng.uniform(80, 220)) for i in pick]
    lost = np.clip(0.8 * burn([circle(lon, lat, r) for *_, lon, lat, r in LOST_LAKES], g) + burn(patches, g), 0, 1)
    return _water(ctx, occ.astype("float32"), lost.astype("float32"), "Synthetic water history from known and lost lakes.")


# ------------------------------------------------------------------ rainfall
# NOAA's ERDDAP is unreachable from many networks and UCSB blocks bulk COG reads; the IRI Data
# Library mirrors CHIRPS and subsets server-side, so each year is one small NetCDF request.
IRI = ("https://iridl.ldeo.columbia.edu/SOURCES/.UCSB/.CHIRPS/.v2p0/.daily-improved/.global/.0p05/.prcp"
       "/X/{w}/{e}/RANGE/Y/{s}/{n}/RANGE/T/(1%20Jan%20{y})/(31%20Dec%20{y})/RANGE/data.nc")
YEARS = range(1995, 2025)
HEAVY_MM = 64.5  # IMD "heavy rain" threshold
RAIN_WORKERS = 6  # be gentle: the mirror is a shared academic service


def _rain_stats(years: list, lats, lons, ctx, msg):
    """years: list of (days, nlat, nlon) arrays. Gumbel (method of moments) for the 100-yr 1-day rain."""
    stack_max = xp.stack([gpu(y).max(axis=0) for y in years])
    annual = xp.stack([gpu(y).sum(axis=0) for y in years]).mean(axis=0)
    heavy = xp.stack([(gpu(y) > HEAVY_MM).sum(axis=0) for y in years]).mean(axis=0)
    beta = stack_max.std(axis=0) * np.sqrt(6) / np.pi
    mu = stack_max.mean(axis=0) - 0.5772 * beta
    t100 = mu - beta * np.log(-np.log(1 - 1 / 100))
    g = ctx.grid
    pts = np.c_[g.lat, g.lon]
    interp = lambda a: RegularGridInterpolator((lats, lons), cpu(a), bounds_error=False, fill_value=None)(pts)
    n = ctx.cells(rain_annual=interp(annual), rain_max1d=interp(t100), heavy_rain_days=interp(heavy))
    return n, msg


def parse_chirps_nc(data: bytes):
    """IRI CHIRPS NetCDF (prcp[T, Y, X]) -> (days, lat, lon) cube with ascending axes, nodata -> 0."""
    with netcdf_file(io.BytesIO(data), mmap=False) as f:
        p = np.maximum(np.asarray(f.variables["prcp"][:], "float32"), 0)
        lats, lons = np.asarray(f.variables["Y"][:], "float64"), np.asarray(f.variables["X"][:], "float64")
    if lats[0] > lats[-1]:
        p, lats = p[:, ::-1], lats[::-1]
    return p, lats, lons


def _chirps_year(y: int):
    url = IRI.format(w=W - 0.05, e=E + 0.05, s=S - 0.05, n=N + 0.05, y=y)
    for attempt in range(4):
        try:
            r = requests.get(url, timeout=HTTP_TIMEOUT * 3, headers={"User-Agent": USER_AGENT})
            r.raise_for_status()
            return parse_chirps_nc(r.content)
        except requests.RequestException:
            if attempt == 3:
                raise
            time.sleep(5 * 2**attempt)


def rain_real(ctx):
    cache = CACHE / f"chirps_{YEARS.start}_{YEARS.stop - 1}.npz"
    if cache.exists():
        z = np.load(cache)
        lats, lons = z["lats"], z["lons"]
        years = [z[f"y{y}"] for y in YEARS]
    else:
        with ThreadPoolExecutor(RAIN_WORKERS) as pool:
            out = list(pool.map(_chirps_year, YEARS))
        years, lats, lons = [a for a, _, _ in out], out[0][1], out[0][2]
        np.savez(cache, lats=lats, lons=lons, **{f"y{y}": a for y, a in zip(YEARS, years)})
    return _rain_stats(years, lats, lons, ctx, f"CHIRPS v2.0 daily (IRI mirror), {YEARS.start}–{YEARS.stop - 1}")


def rain_synth(ctx):
    rng = ctx.rng
    lats = np.arange(S - 0.05, N + 0.1, 0.05)
    lons = np.arange(W - 0.05, E + 0.1, 0.05)
    p_wet = np.array([.03, .03, .08, .25, .40, .45, .50, .55, .60, .55, .25, .08])
    mean_mm = np.array([3, 3, 5, 8, 10, 8, 7, 9, 11, 10, 7, 4])
    spatial = 1 + 0.08 * (lons[None, :] - W) / (E - W) + 0.03 * rng.standard_normal((len(lats), len(lons)))
    years = []
    for y in YEARS:
        months = np.array([date.fromordinal(date(y, 1, 1).toordinal() + d).month - 1 for d in range(365)])
        wet = rng.random((365, len(lats), len(lons))) < p_wet[months][:, None, None]
        amt = rng.gamma(0.45, mean_mm[months][:, None, None] / 0.45, (365, len(lats), len(lons)))
        years.append((wet * amt * spatial).astype("float32"))
    return _rain_stats(years, lats, lons, ctx, "Synthetic monsoon rainfall (gamma model); statistics are real.")


# ---------------------------------------------------------------------- soil
# WCS returns just the city as one small GeoTIFF; the global VRT index alone is 6 MB and times out.
SOILGRIDS = ("https://maps.isric.org/mapserv?map=/map/clay.map&SERVICE=WCS&VERSION=2.0.1&REQUEST=GetCoverage"
             "&COVERAGEID=clay_{d}_mean&FORMAT=GEOTIFF_INT16&SUBSET=X({w},{e})&SUBSET=Y({s},{n})"
             "&SUBSETTINGCRS=http://www.opengis.net/def/crs/EPSG/0/4326&OUTPUTCRS=http://www.opengis.net/def/crs/EPSG/0/4326")


def _soil_layer(d: str):
    out = CACHE / f"soilgrids_clay_{d}.tif"
    if not out.exists():
        r = requests.get(SOILGRIDS.format(d=d, w=W - 0.01, e=E + 0.01, s=S - 0.01, n=N + 0.01),
                         timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT})
        r.raise_for_status()
        if not r.content.startswith((b"II*", b"MM\0*")):
            raise ValueError(f"SoilGrids WCS returned {r.headers.get('content-type')}: {r.text[:120]}")
        part = out.with_suffix(".part")
        part.write_bytes(r.content)
        with rasterio.open(part, "r+") as ds:
            ds.nodata = 0  # WCS writes masked (built-up) cells as 0 without flagging them
        part.rename(out)
    return str(out)


def soil_real(ctx):
    layers = [("0-5cm", 5), ("5-15cm", 10), ("15-30cm", 15)]
    with ThreadPoolExecutor(len(layers)) as pool:
        paths = list(pool.map(_soil_layer, [d for d, _ in layers]))
    reads = [read_to_grid(p, ctx.grid) for p in paths]
    clay = sum(a * w for a, (_, w) in zip(reads, layers)) / 30 / 10  # g/kg -> %
    gap = np.isnan(clay)
    if gap.mean() > 0.8:
        raise ValueError("SoilGrids read incomplete")
    # SoilGrids masks built-up land; fill the urban core from the nearest mapped soil.
    idx = distance_transform_edt(gap, return_distances=False, return_indices=True)
    clay = clay[tuple(idx)]
    return ctx.cells(clay=ctx.grid.agg(clay)), f"SoilGrids 2.0 clay, depth-weighted 0–30 cm ({gap.mean():.0%} urban gap filled from nearest)"


def soil_synth(ctx):
    g = ctx.grid
    X, Y = g.mesh()
    valley = sum(np.exp(-((_dist(X, Y, v) / 1500) ** 2)) for v in VALLEYS)
    clay = np.clip(28 + 7 * cpu(grf((g.height, g.width), 80, ctx.rng)) + 6 * valley, 10, 55)
    return ctx.cells(clay=g.agg(clay)), "Synthetic clay field (higher in valleys)."


def _dist(X, Y, pts):
    from .terrain import _polyline
    return _polyline(X, Y, pts)[0]


# ---------------------------------------------------------------- population
WORLDPOP = "https://data.worldpop.org/GIS/Population/Global_2000_2020_Constrained/2020/BSGM/IND/ind_ppp_2020_constrained.tif"


def _download(url, out):
    """Stream a file to the cache once; rename on success so a partial download is never reused."""
    if not out.exists():
        part = out.with_suffix(".part")
        with requests.get(url, stream=True, timeout=HTTP_TIMEOUT, headers={"User-Agent": USER_AGENT}) as r:
            r.raise_for_status()
            with open(part, "wb") as f:
                for chunk in r.iter_content(1 << 20):
                    f.write(chunk)
        part.rename(out)
    return out


def pop_real(ctx):
    g = ctx.grid
    # WorldPop advertises Accept-Ranges but returns the whole file, so /vsicurl can't window it.
    with rasterio.open(_download(WORLDPOP, CACHE / "worldpop_ind_2020_constrained.tif")) as ds:
        win = from_bounds(W, S, E, N, ds.transform).round_offsets().round_lengths()
        a = ds.read(1, window=win, masked=True).filled(0).astype("float64")
        t = ds.window_transform(win)
    lookup = {h: i for i, h in enumerate(g.h3)}
    sums = np.zeros(g.n)
    for r, c in zip(*np.nonzero(a > 0)):
        lon, lat = t * (c + 0.5, r + 0.5)
        i = lookup.get(h3.latlng_to_cell(lat, lon, CITY["h3_res"]))
        if i is not None:
            sums[i] += a[r, c]
    area = h3.average_hexagon_area(CITY["h3_res"], "km^2")
    return ctx.cells(pop_density=sums / area), f"WorldPop 2020 constrained, {sums.sum():,.0f} people in the Greater Bengaluru grid"


def pop_synth(ctx):
    g = ctx.grid
    built = ctx.raster("built")
    dens = np.clip(built * 28000 * (1 + cpu(grf((g.height, g.width), 20, ctx.rng, 0.25))), 0, None)
    return ctx.cells(pop_density=g.agg(dens)), "Synthetic density scaled from built-up share."
