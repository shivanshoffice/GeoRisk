"""Rule-based layers computed in PostGIS: legal buffers, encroachment, distances and scores."""
import logging
import time

from .. import db
from ..grid import refresh_extent
from ..world import AERODROMES

log = logging.getLogger("etl")

BUFFERS = """
DELETE FROM features WHERE kind IN ('lake_buffer', 'drain_buffer');
INSERT INTO features (kind, name, props, source_type, geom)
SELECT 'lake_buffer', name, jsonb_build_object('buffer_m', 30), source_type,
       ST_Difference(ST_Buffer(geom::geography, 30)::geometry, geom)
FROM features WHERE kind = 'lake';
INSERT INTO features (kind, name, props, source_type, geom)
SELECT 'drain_buffer', name, jsonb_build_object('buffer_m', b, 'class', cls), source_type,
       ST_Buffer(geom::geography, b)::geometry
FROM (SELECT name, source_type, geom, props->>'class' AS cls,
             CASE props->>'class' WHEN 'primary' THEN 50 WHEN 'secondary' THEN 25 ELSE 15 END AS b
      FROM features WHERE kind = 'drain') d;
"""

ENCROACHMENT = """
UPDATE features SET props = props - 'enc' WHERE kind = 'building' AND props ? 'enc';
UPDATE features b SET props = b.props || '{"enc": "lake"}'
FROM features z WHERE b.kind = 'building' AND z.kind IN ('lake', 'lake_buffer') AND ST_Intersects(b.geom, z.geom);
UPDATE features b SET props = b.props || '{"enc": "drain"}'
FROM features z WHERE b.kind = 'building' AND z.kind = 'drain_buffer'
  AND NOT (b.props ? 'enc') AND ST_Intersects(b.geom, z.geom);
"""

BUILDING_STATS = """
UPDATE grid SET bldg_count = 0, encroach_share = 0, bldg_h_avg = NULL;
UPDATE grid g SET bldg_count = s.n, bldg_h_avg = s.h, encroach_share = 100.0 * s.e / s.n
FROM (SELECT c.h3, count(*) AS n, avg((f.props->>'h')::real) AS h,
             count(*) FILTER (WHERE f.props ? 'enc') AS e
      FROM grid c JOIN features f
        ON f.kind = 'building' AND f.geom && c.geom AND ST_Contains(c.geom, ST_PointOnSurface(f.geom))
      GROUP BY c.h3) s
WHERE g.h3 = s.h3;
"""


def nearest(col, kind):
    return f"""UPDATE grid g SET {col} = (
      SELECT min(ST_Distance(f.geom::geography, ST_Centroid(g.geom)::geography))
      FROM (SELECT geom FROM features WHERE kind = '{kind}' ORDER BY geom <-> ST_Centroid(g.geom) LIMIT 4) f)"""


def share(col, kind):
    return f"""UPDATE grid SET {col} = 0;
UPDATE grid g SET {col} = LEAST(100, s.a / ST_Area(g.geom::geography) * 100)
FROM (SELECT c.h3, sum(ST_Area(ST_Intersection(c.geom, f.geom)::geography)) AS a
      FROM grid c JOIN features f ON f.kind = '{kind}' AND ST_Intersects(c.geom, f.geom) GROUP BY c.h3) s
WHERE g.h3 = s.h3"""


FLOOD_SUS = """UPDATE grid SET
  former_water = GREATEST(COALESCE(_lost, 0) * 100, COALESCE(_lost_lake, 0));
UPDATE grid SET flood_sus = 100 * (
    0.35 * LEAST(GREATEST((10 - COALESCE(hand_m, 10)) / 9.5, 0), 1)
  + 0.20 * LEAST(GREATEST((COALESCE(twi, 8) - 8) / 8.0, 0), 1)
  + 0.20 * GREATEST(COALESCE(_occ, 0), COALESCE(former_water, 0)) / 100
  + 0.15 * COALESCE(built_pct, 0) / 100
  + 0.10 * LEAST(GREATEST((5 - COALESCE(slope, 5)) / 5.0, 0), 1))"""

_aero = ", ".join(f"('{n}', {lon}, {lat}, {el})" for n, lon, lat, el in AERODROMES)
HEIGHT_LIMIT = f"""UPDATE grid SET height_limit = 300;
UPDATE grid g SET height_limit = LEAST(300, GREATEST(0, x.lim))
FROM (SELECT c.h3, min(a.elev + LEAST(300, CASE WHEN dd.d <= 4000 THEN 45 ELSE 45 + (dd.d - 4000) / 20.0 END)
                       - COALESCE(c.elevation, a.elev)) AS lim
      FROM grid c CROSS JOIN (VALUES {_aero}) AS a(name, lon, lat, elev)
      CROSS JOIN LATERAL (SELECT ST_Distance(ST_Centroid(c.geom)::geography,
                                 ST_SetSRID(ST_MakePoint(a.lon, a.lat), 4326)::geography) AS d) dd
      WHERE dd.d <= 15000 GROUP BY c.h3) x
WHERE g.h3 = x.h3"""


def run(ctx):
    refresh_extent(ctx.conn)
    steps = [
        ("legal buffers", BUFFERS), ("encroachment", ENCROACHMENT), ("building stats", BUILDING_STATS),
        ("lake distance", nearest("lake_dist", "lake")), ("drain distance", nearest("drain_dist", "drain")),
        ("road distance", nearest("road_dist", "road")), ("hospital distance", nearest("hosp_dist", "hospital")),
        ("fire distance", nearest("fire_dist", "fire_station")), ("hotspot distance", nearest("waterlog_dist", "hotspot")),
        ("lake buffer share", share("lake_buffer_pct", "lake_buffer")),
        ("drain buffer share", share("drain_buffer_pct", "drain_buffer")),
        ("flood susceptibility", FLOOD_SUS), ("height limit", HEIGHT_LIMIT),
    ]
    for name, sql in steps:
        t = time.time()
        ctx.conn.execute(sql)
        log.info("  rules: %-20s %.1fs", name, time.time() - t)
    db.refresh_views(ctx.conn)
    enc = ctx.conn.execute("SELECT count(*) FROM features WHERE kind = 'building' AND props ? 'enc'").fetchone()[0]
    n = ctx.conn.execute("SELECT count(*) FROM grid").fetchone()[0]
    return n, f"{enc:,} buildings inside lake/drain buffers; scores refreshed"
