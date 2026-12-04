"""Raster I/O onto the common grid, and terrain derivation (slope, Vs30, HAND, TWI)."""
import logging
import tempfile

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.features import rasterize
from rasterio.vrt import WarpedVRT
from rasterio.transform import from_origin

from .grid import M_PER_DEG_LAT, M_PER_DEG_LON, RES, Grid, N, W
from .xp import cpu, gpu, ndi, xp

log = logging.getLogger(__name__)

if not hasattr(np, "in1d"):  # pysheds 0.5 still calls np.in1d (removed in NumPy 2.4)
    np.in1d = lambda a, b, **kw: np.isin(a, b, **kw).ravel()


def read_to_grid(src: str, g: Grid, resampling=Resampling.bilinear, factor: int = 1) -> np.ndarray:
    """Warp any raster (local path or URL, any CRS) onto the common grid (optionally `factor`x finer)."""
    path = f"/vsicurl/{src}" if src.startswith("http") else src
    with rasterio.open(path) as ds, WarpedVRT(
        ds, crs="EPSG:4326", resampling=resampling,
        transform=from_origin(W, N, RES / factor, RES / factor),
        width=g.width * factor, height=g.height * factor,
    ) as vrt:
        a = vrt.read(1, masked=True)
    return a.astype("float32").filled(np.nan)


def mosaic(arrays):
    out = arrays[0]
    for a in arrays[1:]:
        out = np.where(np.isnan(out), a, out)
    return out


def block_mean(a, k):
    h, w = a.shape[0] // k, a.shape[1] // k
    return a[: h * k, : w * k].reshape(h, k, w, k).mean(axis=(1, 3))


def burn(geoms, g: Grid, factor: int = 3) -> np.ndarray:
    """Fractional coverage (0–1) of shapes on the common grid via supersampling."""
    if not geoms:
        return np.zeros((g.height, g.width), "float32")
    fine = rasterize(
        geoms, out_shape=(g.height * factor, g.width * factor),
        transform=from_origin(W, N, RES / factor, RES / factor), fill=0, default_value=1, dtype="uint8",
    )
    return block_mean(fine.astype("float32"), factor)


def grf(shape, corr_px: float, rng, amp: float = 1.0):
    """Smooth Gaussian random field (zero mean, unit std * amp) via FFT — runs on GPU when present."""
    white = gpu(rng.standard_normal(shape).astype("float32"))
    ky = xp.fft.fftfreq(shape[0])[:, None]
    kx = xp.fft.rfftfreq(shape[1])[None, :]
    kernel = xp.exp(-2 * (np.pi * corr_px) ** 2 * (kx**2 + ky**2))
    field = xp.fft.irfft2(xp.fft.rfft2(white) * kernel, s=shape)
    field = (field - field.mean()) / (field.std() + 1e-9)
    return field * amp


# ---------------------------------------------------------------- terrain ---
# Wald & Allen (2007) slope -> Vs30 for stable continental regions (piecewise log-linear).
_VS30_SLOPE = np.log10([1e-5, 2e-5, 2e-3, 4e-3, 7.2e-3, 0.013, 0.018, 0.025, 0.05])
_VS30_VALUE = np.array([170, 180, 240, 300, 360, 490, 620, 760, 900], dtype="float32")
DIRMAP = (64, 128, 1, 2, 4, 8, 16, 32)  # N, NE, E, SE, S, SW, W, NW
CHANNEL_CELLS = 400  # ~0.37 km2 upstream area starts a drainage line


def slope_mm(dem):
    """Slope as rise/run (m/m) on a lon/lat grid."""
    d = gpu(dem)
    gy, gx = xp.gradient(d, RES * M_PER_DEG_LAT, RES * M_PER_DEG_LON)
    return xp.hypot(gx, gy)


def derive_terrain(dem: np.ndarray) -> dict:
    """Elevation-derived layers. Uses the GPU for array maths and pysheds (CPU) for flow routing."""
    from pysheds.grid import Grid as SGrid

    dem = np.where(np.isfinite(dem), dem, np.nanmean(dem)).astype("float64")
    s = slope_mm(dem)
    slope_deg = cpu(xp.degrees(xp.arctan(s))).astype("float32")

    # Vs30 uses slope at ~1 km scale (the proxy was calibrated on 30-arc-second DEMs).
    s_smooth = slope_mm(cpu(ndi.uniform_filter(gpu(dem), size=31)))
    vs30 = np.interp(np.log10(np.maximum(cpu(s_smooth), 1e-6)), _VS30_SLOPE, _VS30_VALUE).astype("float32")

    with tempfile.NamedTemporaryFile(suffix=".tif") as tmp:
        with rasterio.open(
            tmp.name, "w", driver="GTiff", width=dem.shape[1], height=dem.shape[0], count=1,
            dtype="float64", crs="EPSG:4326", transform=from_origin(W, N, RES, RES), nodata=-9999,
        ) as ds:
            ds.write(dem, 1)
        sg = SGrid.from_raster(tmp.name)
        r = sg.read_raster(tmp.name)
    flat = sg.resolve_flats(sg.fill_depressions(sg.fill_pits(r)))
    fdir = sg.flowdir(flat, dirmap=DIRMAP)
    acc = sg.accumulation(fdir, dirmap=DIRMAP)
    hand = sg.compute_hand(fdir, flat, acc > CHANNEL_CELLS, dirmap=DIRMAP)

    acc_a = np.asarray(acc, dtype="float32")
    hand = np.asarray(hand, dtype="float32")
    # Pixels that drain off the map without meeting a channel get no HAND: use height above the
    # lowest point within ~2 km instead (a standard relative-elevation proxy).
    if np.isnan(hand).any():
        rel = dem - cpu(ndi.minimum_filter(gpu(dem), size=67))
        hand = np.where(np.isnan(hand), rel, hand)
    cell_w = RES * M_PER_DEG_LON
    tanb = np.tan(np.radians(np.maximum(slope_deg, 0.1)))
    twi = np.log((acc_a + 1) * cell_w / tanb).astype("float32")  # specific catchment area / tan(slope)
    return {
        "dem": dem.astype("float32"),
        "slope": slope_deg,
        "vs30": vs30,
        "hand": np.clip(np.asarray(hand, dtype="float32"), 0, None),
        "twi": twi,
        "acc": acc_a,
        "fdir": np.asarray(fdir, dtype="int32"),
    }


STEP = {64: (-1, 0), 128: (-1, 1), 1: (0, 1), 2: (1, 1), 4: (1, 0), 8: (1, -1), 16: (0, -1), 32: (-1, -1)}


def trace(fdir, acc, starts, max_len=4000):
    """Follow D8 flow downstream from each start pixel; returns pixel paths (used for synthetic drains)."""
    seen = np.zeros(fdir.shape, bool)
    paths = []
    h, w = fdir.shape
    for r, c in starts:
        path = []
        while 0 <= r < h and 0 <= c < w and len(path) < max_len:
            path.append((r, c))
            if seen[r, c]:
                break
            seen[r, c] = True
            step = STEP.get(int(fdir[r, c]))
            if step is None:
                break
            r, c = r + step[0], c + step[1]
        if len(path) > 15:
            paths.append(path)
    return paths
