"""Thin psycopg helpers: COPY-based bulk writes and dataset status."""
import json
import math
from contextlib import contextmanager

import psycopg
import shapely

from common.catalog import lod_view_sql, score_update_sql, ward_view_sql
from common.schema import schema_sql

from .config import DATABASE_URL


@contextmanager
def connect():
    with psycopg.connect(DATABASE_URL, autocommit=True) as conn:
        yield conn


def ensure_schema(conn):
    conn.execute(schema_sql())


def set_status(conn, key, status, provenance=None, rows=0, message=None, backend=None, seconds=None):
    conn.execute(
        """INSERT INTO datasets (key, status, provenance, rows, message, backend, seconds, updated_at)
           VALUES (%s,%s,%s,%s,%s,%s,%s, now())
           ON CONFLICT (key) DO UPDATE SET status=EXCLUDED.status, provenance=EXCLUDED.provenance,
             rows=EXCLUDED.rows, message=EXCLUDED.message, backend=EXCLUDED.backend,
             seconds=EXCLUDED.seconds, updated_at=now()""",
        (key, status, provenance, rows, message, backend, seconds),
    )


def _clean(v):
    if v is None:
        return None
    v = float(v)
    return None if math.isnan(v) or math.isinf(v) else v


def write_cells(conn, h3_ids, columns: dict) -> int:
    """Bulk-update grid columns: COPY into a temp table, then one UPDATE ... FROM."""
    if not columns:
        return 0
    names = list(columns)
    with conn.transaction():
        conn.execute(f"CREATE TEMP TABLE _cells (h3 text, {', '.join(f'{n} real' for n in names)}) ON COMMIT DROP")
        with conn.cursor().copy(f"COPY _cells (h3, {', '.join(names)}) FROM STDIN") as cp:
            for i, h in enumerate(h3_ids):
                cp.write_row([h, *(_clean(columns[n][i]) for n in names)])
        conn.execute(
            f"UPDATE grid g SET {', '.join(f'{n} = c.{n}' for n in names)} FROM _cells c WHERE g.h3 = c.h3"
        )
    return len(h3_ids)


def write_features(conn, kinds, features, source_type) -> int:
    """Replace all features of the given kinds. features: (kind, name, props, shapely geom)."""
    with conn.transaction():
        conn.execute("DELETE FROM features WHERE kind = ANY(%s)", (list(kinds),))
        with conn.cursor().copy("COPY features (kind, name, props, source_type, geom) FROM STDIN") as cp:
            n = 0
            for kind, name, props, geom in features:
                if geom is None or geom.is_empty:
                    continue
                g = shapely.set_srid(shapely.make_valid(geom), 4326)
                cp.write_row([kind, name, json.dumps(props or {}), source_type, shapely.to_wkb(g, hex=True, include_srid=True)])
                n += 1
    return n


def refresh_views(conn):
    """Recompute composite scores, LOD tiles and ward stats, then bump the data version."""
    status = dict(conn.execute("SELECT key, provenance FROM datasets WHERE status = 'ok'").fetchall())
    conn.execute(score_update_sql(status=status))
    conn.execute(lod_view_sql())
    conn.execute(ward_view_sql())
    conn.execute("UPDATE meta SET value = (value::int + 1)::text WHERE key = 'data_version'")
    conn.execute("ANALYZE grid; ANALYZE features;")
