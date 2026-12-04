"""The H3 analysis grid and the common 1-arc-second raster grid that feeds it.

Every raster source is warped onto the same ~30 m pixel grid, then aggregated
to H3 cells with a precomputed pixel->cell index (one bincount per layer).
"""
import h3
import numpy as np
import shapely
from rasterio.transform import from_origin

from common.catalog import CITY

from .config import CACHE
from .xp import cpu

W, S, E, N = CITY["bbox"]
RES = 1 / 3600  # 1 arc-second ≈ 30 m
LAT0 = (S + N) / 2
M_PER_DEG_LAT = 110_574.0
M_PER_DEG_LON = 111_320.0 * np.cos(np.radians(LAT0))


def build_grid(conn) -> int:
    """Polyfill the ward boundary with H3 cells and assign each cell a ward."""
    refresh_extent(conn)
    union = conn.execute("SELECT ST_AsGeoJSON(geom) FROM city_extent").fetchone()[0]
    target = h3.geo_to_h3shape(shapely.from_geojson(union))
    cells = h3.h3shape_to_cells_experimental(target, CITY["h3_res"], contain="overlap")
    parents = {c: h3.cell_to_parent(c, CITY["lod_res"]) for c in cells}
    with conn.transaction():
        conn.execute("TRUNCATE grid, lod_cells")
        for table, rows in (("grid", parents.items()), ("lod_cells", ((p, None) for p in set(parents.values())))):
            cols = "h3, h3_lod, geom" if table == "grid" else "h3, geom"
            with conn.cursor().copy(f"COPY {table} ({cols}) FROM STDIN") as cp:
                for c, parent in rows:
                    wkb = _hex_wkb(c)
                    cp.write_row([c, parent, wkb] if table == "grid" else [c, wkb])
        conn.execute("UPDATE grid g SET ward_id = w.id FROM wards w WHERE ST_Intersects(w.geom, ST_Centroid(g.geom))")
        conn.execute(
            """UPDATE grid g SET ward_id = (SELECT id FROM wards w ORDER BY w.geom <-> ST_Centroid(g.geom) LIMIT 1)
               WHERE ward_id IS NULL"""
        )
    conn.execute("ANALYZE grid")
    return len(parents)


def refresh_extent(conn):
    conn.execute("""
        INSERT INTO city_extent (id, geom)
        SELECT true, ST_Multi(ST_CollectionExtract(ST_Union(geom), 3)) FROM wards
        ON CONFLICT (id) DO UPDATE SET geom = excluded.geom
    """)


def _hex_wkb(cell):
    ring = [(lng, lat) for lat, lng in h3.cell_to_boundary(cell)]
    return shapely.to_wkb(shapely.set_srid(shapely.Polygon(ring), 4326), hex=True, include_srid=True)


class Grid:
    def __init__(self, conn):
        self.width = round((E - W) / RES)
        self.height = round((N - S) / RES)
        self.transform = from_origin(W, N, RES, RES)
        rows = conn.execute(
            "SELECT h3, ST_X(ST_Centroid(geom)), ST_Y(ST_Centroid(geom)) FROM grid ORDER BY h3"
        ).fetchall()
        self.h3 = [r[0] for r in rows]
        self.n = len(rows)
        self.lon = np.array([r[1] for r in rows])
        self.lat = np.array([r[2] for r in rows])
        self.idx = self._pixel_index()

    # -- geometry helpers --------------------------------------------------
    def axes(self):
        lons = W + (np.arange(self.width) + 0.5) * RES
        lats = N - (np.arange(self.height) + 0.5) * RES
        return lons, lats

    def mesh(self):
        lons, lats = self.axes()
        return np.meshgrid(lons, lats)

    def _pixel_index(self):
        key = f"{self.n}_{self.h3[0] if self.h3 else ''}_{self.width}x{self.height}"
        f = CACHE / f"cellidx_{key}.npy"
        if f.exists():
            return np.load(f)
        lookup = {h: i for i, h in enumerate(self.h3)}
        lons, lats = self.axes()
        res = CITY["h3_res"]
        idx = np.full((self.height, self.width), -1, np.int32)
        for r, lat in enumerate(lats):
            idx[r] = [lookup.get(h3.latlng_to_cell(lat, lon, res), -1) for lon in lons]
        np.save(f, idx)
        return idx

    # -- raster -> cells ---------------------------------------------------
    def sample(self, arr, lon, lat):
        a = cpu(arr)
        col = np.clip(((lon - W) / RES).astype(int), 0, self.width - 1)
        row = np.clip(((N - lat) / RES).astype(int), 0, self.height - 1)
        return a[row, col]

    def agg(self, arr, how="mean"):
        a = cpu(arr).astype("float64").ravel()
        i = self.idx.ravel()
        ok = (i >= 0) & np.isfinite(a)
        if how == "mean":
            s = np.bincount(i[ok], a[ok], self.n)
            c = np.bincount(i[ok], minlength=self.n)
            out = np.divide(s, c, out=np.full(self.n, np.nan), where=c > 0)
        elif how in ("min", "max"):
            out = np.full(self.n, np.inf if how == "min" else -np.inf)
            (np.minimum if how == "min" else np.maximum).at(out, i[ok], a[ok])
            out[~np.isfinite(out)] = np.nan
        else:
            raise ValueError(how)
        miss = np.isnan(out)
        if miss.any():  # tiny edge cells with no pixel centre: sample at centroid
            out[miss] = self.sample(arr, self.lon[miss], self.lat[miss])
        return out


def circle(lon, lat, r_m, n=48):
    t = np.linspace(0, 2 * np.pi, n, endpoint=False)
    return shapely.Polygon(
        np.c_[lon + r_m * np.cos(t) / M_PER_DEG_LON, lat + r_m * np.sin(t) / M_PER_DEG_LAT]
    )


def offset(lon, lat, dx_m, dy_m):
    return lon + dx_m / M_PER_DEG_LON, lat + dy_m / M_PER_DEG_LAT
