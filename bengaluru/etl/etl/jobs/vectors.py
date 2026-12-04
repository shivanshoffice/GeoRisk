"""Vector layers: documented lost lakes, OpenStreetMap features and buildings."""
import logging
import subprocess

import numpy as np
import requests
import shapely
from shapely.ops import linemerge, polygonize, unary_union

from common.catalog import CITY

from ..config import CACHE, HTTP_TIMEOUT, USER_AGENT
from ..grid import M_PER_DEG_LAT, M_PER_DEG_LON, circle, offset
from ..raster import burn, trace
from ..world import LAKES, LOST_LAKES, VALLEYS

log = logging.getLogger("etl")
W, S, E, N = CITY["bbox"]


# ------------------------------------------------------------ lost lakes ---
def lost_lakes(ctx):
    shapes = [circle(lon, lat, r) for *_, lon, lat, r in LOST_LAKES]
    feats = [("lost_lake", name, {"now": now, "approx": True}, shp)
             for (name, now, *_), shp in zip(LOST_LAKES, shapes)]
    n = ctx.features(["lost_lake"], feats)
    frac = burn(shapes, ctx.grid)
    ctx.save(lost_lake=frac)
    ctx.cells(_lost_lake=ctx.grid.agg(frac) * 100)
    return n, f"{n} documented lost lakes (approximate outlines)"


# ------------------------------------------------------------------- OSM ---
OVERPASS = ["https://overpass-api.de/api/interpreter", "https://overpass.kumi.systems/api/interpreter"]
BB = f"{S},{W},{N},{E}"
Q = {
    "water": f'[out:json][timeout:180];(way["natural"="water"]({BB});relation["natural"="water"]({BB});'
             f'way["landuse"="reservoir"]({BB}););out geom;',
    "waterway": f'[out:json][timeout:180];way["waterway"~"^(river|canal|stream|drain|ditch)$"]({BB});out geom;',
    "road": f'[out:json][timeout:180];way["highway"~"^(motorway|trunk|primary|secondary)$"]({BB});out geom;',
    "poi": f'[out:json][timeout:180];nwr["amenity"~"^(hospital|clinic|fire_station)$"]({BB});out center;',
}
NOT_LAKE = {"river", "canal", "stream", "wastewater", "ditch", "drain", "swimming_pool", "fountain"}
DRAIN_CLASS = {"river": "primary", "canal": "primary", "stream": "secondary", "drain": "tertiary", "ditch": "tertiary"}


def overpass(query):
    err = None
    for url in OVERPASS:
        try:
            r = requests.post(url, data={"data": query}, timeout=HTTP_TIMEOUT * 2, headers={"User-Agent": USER_AGENT})
            r.raise_for_status()
            return r.json()["elements"]
        except Exception as e:  # try the next mirror
            err = e
    raise err


def _line(geom):
    return shapely.LineString([(p["lon"], p["lat"]) for p in geom]) if geom and len(geom) > 1 else None


def _area_m2(poly):
    return poly.area * M_PER_DEG_LON * M_PER_DEG_LAT


def _polygon(el):
    if el["type"] == "way":
        ln = _line(el.get("geometry"))
        return shapely.Polygon(ln.coords) if ln and ln.is_closed and len(ln.coords) >= 4 else None
    rings = {"outer": [], "inner": []}
    for m in el.get("members", []):
        ln = _line(m.get("geometry"))
        if ln is not None and m.get("role") in rings:
            rings[m["role"]].append(ln)
    outer = unary_union(list(polygonize(linemerge(rings["outer"])))) if rings["outer"] else None
    if outer is None or outer.is_empty:
        return None
    inner = list(polygonize(linemerge(rings["inner"]))) if rings["inner"] else []
    return outer.difference(unary_union(inner)) if inner else outer


def osm_real(ctx):
    feats = []
    for el in overpass(Q["water"]):
        tags = el.get("tags", {})
        if tags.get("water") in NOT_LAKE or tags.get("leisure") == "swimming_pool":
            continue
        poly = _polygon(el)
        if poly is not None and _area_m2(poly) >= 2000:
            feats.append(("lake", tags.get("name", "Unnamed water body"), {"osm": el["id"]}, poly))
    lakes = len(feats)
    if lakes < 20:
        raise ValueError(f"only {lakes} lakes returned")
    for el in overpass(Q["waterway"]):
        ln, ww = _line(el.get("geometry")), el["tags"]["waterway"]
        if ln:
            feats.append(("drain", el["tags"].get("name"), {"class": DRAIN_CLASS[ww], "waterway": ww}, ln))
    for el in overpass(Q["road"]):
        ln = _line(el.get("geometry"))
        if ln:
            feats.append(("road", el["tags"].get("name"), {"class": el["tags"]["highway"]}, ln))
    for el in overpass(Q["poi"]):
        c = el.get("center") or el
        if "lat" in c:
            kind = "fire_station" if el["tags"]["amenity"] == "fire_station" else "hospital"
            feats.append((kind, el["tags"].get("name"), {"amenity": el["tags"]["amenity"]}, shapely.Point(c["lon"], c["lat"])))
    n = ctx.features(["lake", "drain", "road", "hospital", "fire_station"], feats)
    return n, f"OSM via Overpass: {lakes} lakes, {n - lakes} other features"


def _wobbly(lon, lat, r, rng, n=40):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    rr = r * (1 + 0.18 * np.sin(3 * t + rng.uniform(0, 6)) + 0.08 * rng.standard_normal(n))
    return shapely.Polygon(np.c_[lon + rr * np.cos(t) / M_PER_DEG_LON, lat + rr * np.sin(t) / M_PER_DEG_LAT])


def osm_synth(ctx):
    g, rng = ctx.grid, ctx.rng
    feats = [("lake", name, {}, _wobbly(lon, lat, r, rng)) for name, lon, lat, r in LAKES]
    # Drains follow the (synthetic or real) DEM: trace flow downstream from channel heads.
    fdir, acc = ctx.raster("fdir", -1).astype("int32"), ctx.raster("acc", 1)
    lons, lats = g.axes()
    heads = np.argwhere((acc > 600) & (acc < 700))
    heads = heads[rng.choice(len(heads), size=min(400, len(heads)), replace=False)] if len(heads) else []
    for path in trace(fdir, acc, [tuple(h) for h in heads]):
        rr, cc = np.array(path).T
        line = shapely.LineString(np.c_[lons[cc], lats[rr]]).simplify(0.0002)
        top = acc[rr, cc].max()
        cls = "primary" if top > 30000 else "secondary" if top > 6000 else "tertiary"
        feats.append(("drain", None, {"class": cls}, line))
    for v in VALLEYS:
        feats.append(("drain", "Valley channel", {"class": "primary"}, shapely.LineString(v)))
    # Roads: radial arterials + two ring roads.
    cx, cy = CITY["center"]
    for ang in np.arange(0, 360, 30) + rng.uniform(-8, 8, 12):
        pts = [offset(cx, cy, d * np.cos(np.radians(ang + rng.normal(0, 3))), d * np.sin(np.radians(ang))) for d in range(0, 16000, 1000)]
        feats.append(("road", None, {"class": "primary"}, shapely.LineString(pts)))
    for r, cls in ((4500, "primary"), (9000, "trunk")):
        t = np.linspace(0, 2 * np.pi, 90)
        feats.append(("road", "Ring road", {"class": cls}, shapely.LineString(np.c_[cx + r * np.cos(t) / M_PER_DEG_LON, cy + r * 0.95 * np.sin(t) / M_PER_DEG_LAT])))
    for k in range(-12, 13):  # loose lattice of secondary roads, ~1.3 km apart
        a = np.linspace(-16000, 16000, 33)
        wob = rng.normal(0, 120, 33).cumsum() * 0.3
        feats.append(("road", None, {"class": "secondary"}, shapely.LineString([offset(cx, cy, x, k * 1300 + w) for x, w in zip(a, wob)])))
        feats.append(("road", None, {"class": "secondary"}, shapely.LineString([offset(cx, cy, k * 1300 + w, y) for y, w in zip(a, wob)])))
    # Hospitals and fire stations, denser where it's built up.
    built = ctx.raster("built").ravel()
    p = built**2 / (built**2).sum()
    for kind, count in (("hospital", 70), ("fire_station", 18)):
        for k in rng.choice(built.size, size=count, replace=False, p=p):
            r, c = divmod(int(k), g.width)
            feats.append((kind, f"{kind.replace('_', ' ').title()} (synthetic)", {}, shapely.Point(lons[c], lats[r])))
    n = ctx.features(["lake", "drain", "road", "hospital", "fire_station"], feats)
    return n, f"Synthetic lakes, DEM-traced drains, roads and facilities ({n} features)"


# ------------------------------------------------------------- buildings ---
def buildings_real(ctx):
    import pyarrow.parquet as pq

    out = CACHE / "overture_buildings.parquet"
    if not out.exists():
        part = out.with_suffix(".part")  # rename on success, so an interrupted download is never reused
        subprocess.run(
            ["overturemaps", "download", f"--bbox={W},{S},{E},{N}", "-f", "geoparquet", "--type=building", "-o", str(part)],
            check=True, timeout=7200,
        )
        part.rename(out)
    pf = pq.ParquetFile(out)
    cols = [c for c in ("geometry", "height", "num_floors") if c in pf.schema_arrow.names]

    def rows():
        for batch in pf.iter_batches(columns=cols, batch_size=50_000):
            d = batch.to_pydict()
            geoms = shapely.from_wkb(d["geometry"])
            for i, gm in enumerate(geoms):
                h = d.get("height", [None] * len(geoms))[i]
                f = d.get("num_floors", [None] * len(geoms))[i]
                yield "building", None, {"h": round(h if h else f * 3.2, 1) if (h or f) else None}, gm

    n = ctx.features(["building"], rows())
    return n, f"Overture buildings: {n:,} footprints"


def buildings_synth(ctx):
    g, rng = ctx.grid, ctx.rng
    built = g.agg(ctx.raster("built"))
    water = ctx.raster("water")
    counts = rng.poisson(np.nan_to_num(built) * 5)
    idx = np.repeat(np.arange(g.n), counts)
    m = len(idx)
    ang, rad = rng.uniform(0, 2 * np.pi, m), 60 * np.sqrt(rng.random(m))
    lon = g.lon[idx] + rad * np.cos(ang) / M_PER_DEG_LON
    lat = g.lat[idx] + rad * np.sin(ang) / M_PER_DEG_LAT
    keep = g.sample(water, lon, lat) < 0.5
    lon, lat = lon[keep], lat[keep]
    m = len(lon)
    w, d, th = rng.uniform(8, 24, m), rng.uniform(8, 20, m), rng.uniform(0, np.pi, m)
    corners = np.array([[-1, -1], [1, -1], [1, 1], [-1, 1], [-1, -1]]) / 2
    dx = (corners[None, :, 0] * w[:, None]) * np.cos(th)[:, None] - (corners[None, :, 1] * d[:, None]) * np.sin(th)[:, None]
    dy = (corners[None, :, 0] * w[:, None]) * np.sin(th)[:, None] + (corners[None, :, 1] * d[:, None]) * np.cos(th)[:, None]
    polys = shapely.polygons(np.stack([lon[:, None] + dx / M_PER_DEG_LON, lat[:, None] + dy / M_PER_DEG_LAT], axis=-1))
    cx, cy = CITY["center"]
    r = np.hypot((lon - cx) * M_PER_DEG_LON, (lat - cy) * M_PER_DEG_LAT)
    h = rng.lognormal(np.log(8), 0.45, m) * (1 + 1.2 * np.exp(-((r / 5000) ** 2)))
    for tx, ty in ((77.695, 12.930), (77.750, 12.975), (77.622, 13.045)):  # ORR, Whitefield, Manyata tech parks
        near = np.hypot((lon - tx) * M_PER_DEG_LON, (lat - ty) * M_PER_DEG_LAT) < 1500
        tall = near & (rng.random(m) < 0.35)
        h[tall] = rng.uniform(25, 75, tall.sum())
    n = ctx.features(["building"], (("building", None, {"h": round(float(hh), 1)}, p) for p, hh in zip(polys, h)))
    return n, f"Synthetic footprints scaled to built-up share ({n:,})"
