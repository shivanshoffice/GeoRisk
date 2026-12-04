"""Layers with no open real source in this POC. Each is shaped by real-or-fallback inputs
(DEM, land cover, water history) so patterns are plausible, and each is flagged synthetic."""
import numpy as np
import shapely

from ..grid import M_PER_DEG_LAT, M_PER_DEG_LON, RES
from ..raster import grf
from ..xp import cpu, gpu, ndi


def _shape(ctx):
    return ctx.grid.height, ctx.grid.width


def groundwater(ctx):
    g = ctx.grid
    X, _ = g.mesh()
    built, hand = ctx.raster("built"), ctx.raster("hand", 5.0)
    gw = 9 + 22 * built + 1.2 * np.clip(hand, 0, 12) + 8 * (X - X.min()) / np.ptp(X) + cpu(grf(_shape(ctx), 40, ctx.rng, 4))
    gw = np.clip(gw, 3, 60)
    ctx.save(gw=gw)
    return ctx.cells(gw_depth=g.agg(gw)), "Deeper under dense, eastern and higher ground."


def insar(ctx):
    built, gw = ctx.raster("built"), ctx.raster("gw", 15.0)
    lost, lost_lake = ctx.raster("lost"), ctx.raster("lost_lake")
    rate = -(0.6 + 5 * lost_lake + 3.5 * lost + 4 * built * np.clip((gw - 15) / 30, 0, 1))
    rate = rate * (1 + cpu(grf(_shape(ctx), 15, ctx.rng, 0.3))) + cpu(grf(_shape(ctx), 6, ctx.rng, 0.6))
    return ctx.cells(subsidence=ctx.grid.agg(rate)), "Sinking concentrated on filled lakes and over-pumped areas."


def heat(ctx):
    lst = 31 + 8.5 * ctx.raster("built") - 6 * ctx.raster("tree") - 4 * ctx.raster("water")
    lst = lst + cpu(grf(_shape(ctx), 40, ctx.rng, 0.8))
    return ctx.cells(lst=ctx.grid.agg(lst)), "Hotter where paved, cooler under trees and near water."


def flood_model(ctx):
    """HAND-based inundation: stage grows with upstream area; depth = stage - HAND (uncalibrated)."""
    hand, acc = ctx.raster("hand", 10.0), ctx.raster("acc", 1.0)
    upstream_km2 = acc * (RES * M_PER_DEG_LON) * (RES * M_PER_DEG_LAT) / 1e6
    stage = 0.4 + 0.9 * np.log10(1 + upstream_km2)
    stage = cpu(ndi.maximum_filter(gpu(stage.astype("float32")), size=9))  # carry channel stage onto banks
    depth = np.clip(stage - hand, 0, 3.5)
    ctx.save(flood_depth=depth)
    return ctx.cells(flood_depth_100=ctx.grid.agg(depth, "max")), "HAND inundation with assumed stage heights."


def hotspots(ctx):
    g, rng = ctx.grid, ctx.rng
    hand, built = ctx.raster("hand", 10.0), ctx.raster("built")
    score = np.where((hand < 1.5) & (built > 0.55), (1.5 - hand) * built + 0.3 * rng.random(hand.shape), 0)
    lons, lats = g.axes()
    picked = []
    for k in np.argsort(score.ravel())[::-1][:20000]:
        if score.flat[k] <= 0 or len(picked) >= 45:
            break
        r, c = divmod(int(k), g.width)
        lon, lat = lons[c], lats[r]
        if all(np.hypot((lon - x) * M_PER_DEG_LON, (lat - y) * M_PER_DEG_LAT) > 700 for x, y in picked):
            picked.append((lon, lat))
    feats = [("hotspot", f"Waterlogging spot H{i:02d}", {"severity": int(rng.integers(1, 4)),
              "events_per_yr": int(rng.integers(1, 7))}, shapely.Point(lon, lat))
             for i, (lon, lat) in enumerate(picked, 1)]
    n = ctx.features(["hotspot"], feats)
    return n, f"{n} spots on low, paved ground."
