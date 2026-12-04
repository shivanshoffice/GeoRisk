"""Ward boundaries + H3 grid, and the elevation model with its derived layers."""
import json

import numpy as np
import shapely

from common.catalog import CITY

from ..config import INPUT_DIR
from ..grid import M_PER_DEG_LAT, M_PER_DEG_LON, build_grid
from ..raster import derive_terrain, grf, mosaic, read_to_grid
from ..world import LAKES, RIDGE, VALLEYS
from ..xp import cpu

COP_DEM = "https://copernicus-dem-30m.s3.amazonaws.com/Copernicus_DSM_COG_10_{t}_DEM/Copernicus_DSM_COG_10_{t}_DEM.tif"


def _polys(geom):
    parts = [p for p in shapely.get_parts(shapely.make_valid(geom)) if p.geom_type in ("Polygon", "MultiPolygon")]
    return shapely.MultiPolygon([q for p in parts for q in shapely.get_parts(p)])


def _write_wards(ctx, wards):
    conn = ctx.conn
    with conn.transaction():
        conn.execute("TRUNCATE wards")
        with conn.cursor().copy("COPY wards (id, name, geom) FROM STDIN") as cp:
            for wid, name, geom in wards:
                g = shapely.set_srid(_polys(geom), 4326)
                cp.write_row([wid, name, shapely.to_wkb(g, hex=True, include_srid=True)])
    n = build_grid(conn)
    ctx.load_grid()
    return n


def boundary_real(ctx):
    with (INPUT_DIR / "gba-wards.geojson").open(encoding="utf-8") as stream:
        feats = json.load(stream)["features"]
    wards = [
        (int(f["properties"]["corporation_id"]) * 1000 + int(f["properties"]["ward_no"]),
         f"{f['properties']['ward_name']} · {f['properties']['corporation']}",
         shapely.geometry.shape(f["geometry"]))
        for f in feats
    ]
    if len(wards) != 369 or len({ward[0] for ward in wards}) != 369:
        raise ValueError("Expected 369 unique wards in the Greater Bengaluru boundary snapshot")
    n = _write_wards(ctx, wards)
    return n, f"{len(wards)} wards, {n:,} H3 cells"


def boundary_synth(ctx):
    """Ellipse of BBMP's size split into 243 Voronoi zones."""
    cx, cy = CITY["center"]
    t = np.linspace(0, 2 * np.pi, 120, endpoint=False)
    shell = shapely.Polygon(np.c_[cx + 15500 * np.cos(t) / M_PER_DEG_LON, cy + 14700 * np.sin(t) / M_PER_DEG_LAT])
    pts = []
    while len(pts) < 243:
        p = shapely.Point(ctx.rng.uniform(*shell.bounds[0::2]), ctx.rng.uniform(*shell.bounds[1::2]))
        if shell.contains(p):
            pts.append(p)
    cells = shapely.get_parts(shapely.voronoi_polygons(shapely.MultiPoint(pts), extend_to=shell))
    wards = [(i, f"Zone {i} (synthetic)", c.intersection(shell)) for i, c in enumerate(cells, 1)]
    n = _write_wards(ctx, wards)
    return n, f"{len(wards)} synthetic zones, {n:,} H3 cells"


def _terrain(ctx, dem, msg):
    t = derive_terrain(dem)
    ctx.save(**t)
    g = ctx.grid
    n = ctx.cells(
        elevation=g.agg(t["dem"]), slope=g.agg(t["slope"]), vs30=g.agg(t["vs30"]),
        hand_m=g.agg(t["hand"]), twi=g.agg(t["twi"]),
    )
    return n, msg


def dem_real(ctx):
    tiles = ["N12_00_E077_00", "N13_00_E077_00"]
    sources = [(INPUT_DIR / "rasters" / f"dem-{tile[:3].lower()}.tif", tile) for tile in tiles]
    dem = mosaic([read_to_grid(str(path) if path.exists() else COP_DEM.format(t=tile), ctx.grid)
                  for path, tile in sources])
    if np.isnan(dem).mean() > 0.01:
        raise ValueError("DEM coverage incomplete")
    return _terrain(ctx, dem, "Copernicus GLO-30 (2 tiles)")


def _polyline(X, Y, pts):
    """Distance (m) from every pixel to a polyline, and chainage (m) of the closest point."""
    best_d = np.full(X.shape, np.inf, "float32")
    best_s = np.zeros(X.shape, "float32")
    s0 = 0.0
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        ax, ay = (x2 - x1) * M_PER_DEG_LON, (y2 - y1) * M_PER_DEG_LAT
        px, py = (X - x1) * M_PER_DEG_LON, (Y - y1) * M_PER_DEG_LAT
        L2 = ax * ax + ay * ay
        u = np.clip((px * ax + py * ay) / L2, 0, 1)
        d = np.hypot(px - u * ax, py - u * ay)
        closer = d < best_d
        best_d[closer], best_s[closer] = d[closer], (s0 + u * np.sqrt(L2))[closer]
        s0 += np.sqrt(L2)
    return best_d, best_s


def dem_synth(ctx):
    """Ridge through the centre, three main valleys draining away, lakes in hollows."""
    g, rng = ctx.grid, ctx.rng
    X, Y = g.mesh()
    W, S, E, N = CITY["bbox"]
    d_ridge, _ = _polyline(X, Y, RIDGE)
    z = 885 + 50 * np.exp(-((d_ridge / 7000) ** 2)) - 20 * (X - W) / (E - W) - 8 * (N - Y) / (N - S)
    for v in VALLEYS:
        d, s = _polyline(X, Y, v)
        z -= (12 + 0.001 * s) * np.exp(-((d / 900) ** 2))
    for _, lon, lat, r in LAKES:
        d = np.hypot((X - lon) * M_PER_DEG_LON, (Y - lat) * M_PER_DEG_LAT)
        z -= 5 * np.exp(-((d / (r * 1.2)) ** 2))
    shape = (g.height, g.width)
    z = z + cpu(grf(shape, 60, rng, 3.5)) + cpu(grf(shape, 6, rng, 0.6))
    return _terrain(ctx, z.astype("float32"), "Synthetic ridge-and-valley DEM; derivations are real.")
