"""Database schema (idempotent). Grid value columns are generated from the catalogue."""
from .catalog import HELPERS, value_columns

BASE = """
CREATE EXTENSION IF NOT EXISTS postgis;
CREATE EXTENSION IF NOT EXISTS btree_gist;

CREATE TABLE IF NOT EXISTS meta (key text PRIMARY KEY, value text NOT NULL);
INSERT INTO meta VALUES ('data_version', '0') ON CONFLICT DO NOTHING;

CREATE TABLE IF NOT EXISTS datasets (
  key text PRIMARY KEY,
  status text NOT NULL,            -- running | ok | failed
  provenance text,                 -- real | derived | synthetic
  rows bigint DEFAULT 0,
  message text,
  backend text,                    -- cpu | gpu | sql
  seconds real,
  updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS wards (
  id int PRIMARY KEY,
  name text NOT NULL,
  geom geometry(MultiPolygon, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS wards_gix ON wards USING gist (geom);
CREATE TABLE IF NOT EXISTS city_extent (
  id boolean PRIMARY KEY DEFAULT true CHECK (id),
  geom geometry(MultiPolygon, 4326) NOT NULL
);

CREATE TABLE IF NOT EXISTS grid (
  h3 text PRIMARY KEY,
  h3_lod text NOT NULL,
  ward_id int,
  geom geometry(Polygon, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS grid_gix ON grid USING gist (geom);
CREATE INDEX IF NOT EXISTS grid_lod_ix ON grid (h3_lod);
CREATE INDEX IF NOT EXISTS grid_ward_ix ON grid (ward_id);

-- exact parent hexagons for zoomed-out tiles (6 vertices each)
CREATE TABLE IF NOT EXISTS lod_cells (h3 text PRIMARY KEY, geom geometry(Polygon, 4326) NOT NULL);

CREATE TABLE IF NOT EXISTS features (
  id bigserial PRIMARY KEY,
  kind text NOT NULL,              -- lake | drain | road | hospital | fire_station | building | ...
  name text,
  props jsonb NOT NULL DEFAULT '{}',
  source_type text NOT NULL DEFAULT 'real',
  geom geometry(Geometry, 4326) NOT NULL
);
CREATE INDEX IF NOT EXISTS features_kind_gix ON features USING gist (kind, geom);
"""


def schema_sql() -> str:
    cols = "\n".join(
        f"ALTER TABLE grid ADD COLUMN IF NOT EXISTS {c} real;" for c in (*value_columns(), *HELPERS)
    )
    return BASE + cols


def engagement_schema_sql() -> str:
    """Small demo workflow tables; safe to apply when an existing ETL run is already complete."""
    return """
CREATE TABLE IF NOT EXISTS satellite_requests (
  id uuid PRIMARY KEY,
  request_key uuid NOT NULL UNIQUE,
  geometry jsonb NOT NULL,
  buffer_m int NOT NULL,
  mode text NOT NULL CHECK (mode IN ('latest', 'archive')),
  start_date date,
  end_date date,
  resolutions_m int[] NOT NULL,
  resolution_tiers text[] NOT NULL DEFAULT ARRAY['mid','high']::text[],
  target_url text NOT NULL,
  status text NOT NULL DEFAULT 'recorded',
  requested_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE satellite_requests ADD COLUMN IF NOT EXISTS resolution_tiers text[] NOT NULL DEFAULT ARRAY['mid','high']::text[];
CREATE TABLE IF NOT EXISTS report_snapshots (
  id uuid PRIMARY KEY,
  owner_hash text NOT NULL,
  report jsonb NOT NULL,
  geometry jsonb,
  buffer_m int,
  data_version text NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE report_snapshots ADD COLUMN IF NOT EXISTS geometry jsonb;
ALTER TABLE report_snapshots ADD COLUMN IF NOT EXISTS buffer_m int;
CREATE INDEX IF NOT EXISTS report_snapshots_owner_ix ON report_snapshots (owner_hash, created_at DESC);
"""
