"""Single source of truth for datasets, parameters and scoring.

Shared by the API and the ETL so that names, units, thresholds and provenance
rules can never drift apart.
"""
from __future__ import annotations

from dataclasses import dataclass

CITY = {
    "name": "Greater Bengaluru",
    "bbox": [77.45, 12.82, 77.80, 13.155],  # W, S, E, N
    "center": [77.595, 12.972],
    "h3_res": 10,  # ~0.015 km2 cells, ~75 m edge
    "lod_res": 9,  # coarser cells for zoomed-out tiles
}

PROVENANCE = ("real", "derived", "synthetic")


@dataclass(frozen=True)
class Dataset:
    key: str
    label: str
    source: str
    url: str
    best: str  # best achievable provenance: real | derived | synthetic
    note: str = ""
    derivation: str | None = None
    as_of: str | None = None


DATASETS: dict[str, Dataset] = {d.key: d for d in [
    Dataset("boundary", "Greater Bengaluru ward boundaries (369)", "GBA via OpenCity and Civic Data Commons",
            "https://data.opencity.in/dataset/gba-wards-delimitation-2025", "real",
            "The final 369-ward map across all five Bengaluru city corporations.", as_of="2025-12"),
    Dataset("dem", "Copernicus DEM GLO-30", "ESA / Airbus",
            "https://registry.opendata.aws/copernicus-dem/", "real"),
    Dataset("landcover", "ESA WorldCover 2021 (10 m)", "ESA",
            "https://esa-worldcover.org", "real", as_of="2021"),
    Dataset("surface_water", "JRC Global Surface Water 1984–2021", "EC JRC",
            "https://global-surface-water.appspot.com", "real", as_of="2021"),
    Dataset("rainfall", "CHIRPS v2 daily rainfall 1995–2024", "UCSB CHC via IRI Data Library",
            "https://www.chc.ucsb.edu/data/chirps", "real", as_of="2024"),
    Dataset("soil", "SoilGrids 2.0 clay 0–30 cm", "ISRIC",
            "https://soilgrids.org", "real"),
    Dataset("osm", "Lakes, drains, roads, hospitals, fire stations", "OpenStreetMap (Overpass)",
            "https://www.openstreetmap.org/copyright", "real"),
    Dataset("buildings", "Building footprints and heights", "Overture Maps",
            "https://overturemaps.org", "real"),
    Dataset("population", "Ward census population density", "Greater Bengaluru ward delimitation data",
            "https://data.opencity.in/dataset/gba-wards-delimitation-2025", "derived",
            "2011 census totals published with the December 2025 ward mapping. Density is uniform within a ward.",
            "Divided each ward’s 2011 census population by its published area.", as_of="2011"),
    Dataset("lost_lakes", "Documented lost lakes (approx. locations)", "Public reporting",
            "https://www.thenewsminute.com/karnataka/lost-lakes-encroached-drains-why-some-parts-bengaluru-flooded-worse-others-70334",
            "derived", "Approximate centres and radii; for orientation only.",
            "Mapped approximate former lake outlines from documented locations and estimated radii."),
    Dataset("insar", "Ground movement", "Synthetic placeholder",
            "", "synthetic", "Real path: Sentinel-1 / NISAR PS-InSAR time series."),
    Dataset("groundwater", "Modelled groundwater depth", "Reinecke et al. · global groundwater model ensemble",
            "https://doi.org/10.5281/zenodo.7538161", "derived",
            "Model ensemble release 2023-11-28. Roughly 5 arcminute cells. CC BY 4.0.",
            "Resampled the published groundwater model ensemble and averaged depths within each grid cell.", as_of="2023-11-28"),
    Dataset("seismic", "Published seismic zoning", "National Centre for Seismology · BIS",
            "https://riseq.seismo.gov.in/assets/map/layers/India_zone_6.js", "real",
            "IS 1893 (Part 1):2016 regional zones.", as_of="2016"),
    Dataset("landslide", "Published landslide susceptibility", "NASA Goddard Space Flight Center",
            "https://gis.earthdata.nasa.gov/portal/home/item.html?id=d9c8e1279e3e48c2ab3dd318a6649b3a", "real",
            "Stanley and Kirschbaum 2017 global model, approximately 1 km.", as_of="2017"),
    Dataset("flood_model", "100-yr flood depth", "Synthetic model",
            "", "synthetic", "HAND inundation with assumed stage heights; no gauge calibration."),
    Dataset("hotspots", "Waterlogging hotspots", "Synthetic placeholder",
            "", "synthetic", "Real path: BBMP / KSNDMC hotspot lists."),
    Dataset("heat", "Land surface temperature", "Synthetic placeholder",
            "", "synthetic", "Real path: Landsat Collection 2 surface temperature."),
    Dataset("rules", "Buffers, encroachment, distances and scores", "Computed in PostGIS",
            "", "derived", "Buffer widths follow RMP 2015 as restored by the Supreme Court (2019).",
            "Applied spatial buffer, overlap and distance calculations, then combined weighted indicator scores."),
]}


@dataclass(frozen=True)
class Param:
    key: str
    label: str
    unit: str
    cat: str
    deps: tuple[str, ...]
    kind: str  # real | derived (provenance when every dep is real)
    good: float | None = None  # value at risk 0
    bad: float | None = None  # value at risk 100
    weight: float = 1.0  # 0 = informational only
    agg: str = "mean"  # mean | min | max
    dp: int = 1
    hint: str = ""
    ramp: str = "risk"  # map colour ramp: risk | water | heat | terrain | green | neutral


CATEGORIES = {
    "flood": ("Flood & water", 0.30),
    "ground": ("Ground & geology", 0.25),
    "legal": ("Encroachment & legal", 0.20),
    "climate": ("Urban & climate", 0.15),
    "access": ("Access & response", 0.10),
}

P = Param
PARAMS: list[Param] = [
    # Flood & water
    P("flood_sus", "Flood susceptibility", "/100", "flood", ("dem", "landcover", "surface_water"), "derived",
      20, 80, 3, dp=0, hint="Combined index of low ground, wetness, water history and paving."),
    P("flood_depth_100", "100-yr flood depth", "m", "flood", ("dem", "flood_model"), "derived",
      0, 1.5, 2, "max", 2, "Modelled water depth in a 1-in-100-year flood.", "water"),
    P("hand_m", "Height above drain", "m", "flood", ("dem",), "derived",
      10, 0.5, 1, "min", 1, "Height above the nearest natural drainage line. Lower floods sooner.", "terrain"),
    P("twi", "Wetness index", "", "flood", ("dem",), "derived",
      8, 16, 1, dp=1, hint="Where water naturally collects (topographic wetness index).", ramp="water"),
    P("waterlog_dist", "Waterlogging spot", "m", "flood", ("hotspots",), "derived",
      2000, 100, 2, "min", 0, "Distance to the nearest reported waterlogging spot."),
    P("drain_dist", "Drain proximity", "m", "flood", ("osm",), "derived",
      500, 15, 1, "min", 0, "Distance to the nearest stormwater drain or stream."),
    P("lake_dist", "Lake proximity", "m", "flood", ("osm",), "derived",
      1000, 30, 1, "min", 0, "Distance to the nearest lake edge."),
    P("rain_max1d", "Extreme rain (100-yr)", "mm/day", "flood", ("rainfall",), "derived",
      150, 260, 0.5, "max", 0, "1-day rainfall expected once in 100 years.", "water"),
    P("heavy_rain_days", "Heavy-rain days", "days/yr", "flood", ("rainfall",), "derived",
      1, 4, 0.5, dp=1, hint="Days per year above 64.5 mm (IMD 'heavy rain').", ramp="water"),
    P("rain_annual", "Annual rain", "mm", "flood", ("rainfall",), "derived",
      weight=0, dp=0, hint="Mean annual rainfall.", ramp="water"),
    # Ground & geology
    P("subsidence", "Ground movement", "mm/yr", "ground", ("insar",), "real",
      0, -10, 2, "min", 1, "Vertical ground motion. Negative means sinking."),
    P("former_water", "Former water body", "%", "ground", ("surface_water", "lost_lakes"), "derived",
      0, 50, 2, "max", 0, "Share of land that was a lake, tank or wetland and is now dry or built."),
    P("clay", "Clay content", "%", "ground", ("soil",), "real",
      20, 50, 1, dp=0, hint="Topsoil clay. High clay swells and shrinks with the monsoon.", ramp="terrain"),
    P("vs30", "Ground stiffness", "m/s", "ground", ("dem",), "derived",
      760, 250, 1, "min", 0, "Shear-wave velocity proxy (Vs30). Softer ground amplifies shaking.", "terrain"),
    P("seismic_zone", "Seismic zone", "", "ground", ("seismic",), "real",
      2, 5, 1, "max", 0, "Published regional zoning under IS 1893 (Part 1):2016."),
    P("landslide_sus", "Landslide susceptibility", "class", "ground", ("landslide",), "real",
      1, 5, 1, "max", 0, "NASA regional susceptibility from class 1 (very low) to class 5 (very high)."),
    P("gw_depth", "Modelled groundwater depth", "m", "ground", ("groundwater",), "derived",
      20, 1, 1, dp=0, hint="Depth below ground in a global steady-state model. Shallower values indicate higher groundwater exposure.", ramp="water"),
    P("slope", "Slope", "°", "ground", ("dem",), "derived",
      2, 12, 0.5, "max", 1, "Terrain slope.", "terrain"),
    P("elevation", "Elevation", "m", "ground", ("dem",), "real",
      weight=0, dp=0, hint="Height above sea level.", ramp="terrain"),
    # Encroachment & legal
    P("lake_buffer_pct", "Lake buffer", "%", "legal", ("osm",), "derived",
      0, 30, 2, "max", 0, "Share of land inside the 30 m no-build buffer around lakes (RMP 2015)."),
    P("drain_buffer_pct", "Drain buffer", "%", "legal", ("osm",), "derived",
      0, 30, 2, "max", 0, "Share of land inside drain buffers (50/25/15 m by drain size)."),
    P("encroach_share", "Encroaching buildings", "%", "legal", ("osm", "buildings"), "derived",
      0, 10, 2, "max", 1, "Share of buildings that sit inside a lake or drain buffer."),
    P("height_limit", "Height limit", "m", "legal", ("dem",), "derived",
      150, 20, 1, "min", 0, "Approx. max building height near airfields (simplified AAI rule)."),
    # Urban & climate
    P("lst", "Surface heat", "°C", "climate", ("heat",), "real",
      30, 42, 2, dp=1, hint="Summer daytime land surface temperature.", ramp="heat"),
    P("built_pct", "Built-up", "%", "climate", ("landcover",), "derived",
      30, 90, 1, dp=0, hint="Share of land that is built or paved."),
    P("tree_pct", "Tree cover", "%", "climate", ("landcover",), "derived",
      30, 2, 1, dp=0, hint="Share of land under tree canopy.", ramp="green"),
    P("pop_density", "Population", "/km²", "climate", ("population",), "derived",
      5000, 40000, 1, dp=0, hint="Residents per square kilometre (exposure).", ramp="neutral"),
    P("bldg_count", "Buildings", "/cell", "climate", ("buildings",), "derived",
      weight=0, dp=0, hint="Building footprints per grid cell.", ramp="neutral"),
    P("bldg_h_avg", "Avg building height", "m", "climate", ("buildings",), "derived",
      weight=0, dp=1, hint="Mean height of buildings.", ramp="neutral"),
    # Access & response
    P("hosp_dist", "Nearest hospital", "m", "access", ("osm",), "derived",
      500, 3000, 1, "min", 0, "Distance to the nearest hospital or clinic."),
    P("fire_dist", "Nearest fire station", "m", "access", ("osm",), "derived",
      1000, 5000, 1, "min", 0, "Distance to the nearest fire station."),
    P("road_dist", "Main road", "m", "access", ("osm",), "derived",
      100, 1000, 1, "min", 0, "Distance to the nearest primary or secondary road."),
]
PARAM = {p.key: p for p in PARAMS}

DERIVATIONS = {
    "flood_sus": "Combined height above drainage, wetness, water history, built-up cover and slope in a weighted index.",
    "flood_depth_100": "Estimated inundation depth from height above drainage and assumed water levels.",
    "hand_m": "Routed flow over the elevation model and measured height above the downstream drainage channel.",
    "twi": "Calculated the logarithm of upslope contributing area per unit width divided by the tangent of slope.",
    "waterlog_dist": "Measured the distance from each grid cell centre to the nearest waterlogging point.",
    "drain_dist": "Measured the distance from each grid cell centre to the nearest mapped drain or stream.",
    "lake_dist": "Measured the distance from each grid cell centre to the nearest mapped lake.",
    "rain_max1d": "Fit a Gumbel distribution to annual daily rainfall maxima to estimate the 100-year rainfall.",
    "heavy_rain_days": "Counted days above 64.5 mm in daily rainfall data and averaged the yearly counts.",
    "rain_annual": "Summed daily rainfall for each year and averaged those annual totals.",
    "former_water": "Used the larger share from JRC water-loss pixels and approximate former lake outlines.",
    "vs30": "Estimated shear-wave velocity from terrain slope smoothed to about 1 km using the Wald–Allen relationship.",
    "gw_depth": DATASETS["groundwater"].derivation,
    "slope": "Calculated the terrain gradient from changes in elevation between neighbouring pixels.",
    "lake_buffer_pct": "Measured the share of each grid cell overlapping the 30 m buffer outside mapped lakes.",
    "drain_buffer_pct": "Measured the share of each grid cell overlapping mapped drain buffers of 50, 25 or 15 m.",
    "encroach_share": "Divided the count of buildings intersecting a mapped lake or buffer by the total building count.",
    "height_limit": "Subtracted local ground elevation from a simplified height surface around nearby aerodromes.",
    "built_pct": "Measured the share of ESA WorldCover pixels classed as built-up within each grid cell.",
    "tree_pct": "Measured the share of ESA WorldCover pixels classed as tree cover within each grid cell.",
    "pop_density": DATASETS["population"].derivation,
    "bldg_count": "Counted mapped building footprints assigned to each grid cell using a point inside each footprint.",
    "bldg_h_avg": "Averaged the available mapped building heights within each grid cell.",
    "hosp_dist": "Measured the distance from each grid cell centre to the nearest mapped hospital or clinic.",
    "fire_dist": "Measured the distance from each grid cell centre to the nearest mapped fire station.",
    "road_dist": "Measured the distance from each grid cell centre to the nearest mapped main road.",
}

# Composite scores are stored per cell and exposed as map layers too.
SCORE_KEYS = {f"risk_{c}": f"{label} score" for c, (label, _) in CATEGORIES.items()} | {"risk_overall": "Overall risk"}
# Hidden helper columns written by the ETL (not shown as parameters).
HELPERS = ("_occ", "_lost", "_lost_lake")

GRADES = [(20, "A", "Very low"), (40, "B", "Low"), (60, "C", "Moderate"), (80, "D", "High"), (101, "E", "Very high")]


def grade(score: float | None) -> tuple[str, str] | tuple[None, None]:
    if score is None:
        return None, None
    for limit, g, label in GRADES:
        if score < limit:
            return g, label
    return "E", "Very high"


def risk(value: float | None, p: Param) -> float | None:
    """Linear risk 0–100 between the param's good and bad values."""
    if value is None or p.weight == 0 or p.good is None or p.bad is None:
        return None
    t = (value - p.good) / (p.bad - p.good)
    return round(min(max(t, 0.0), 1.0) * 100, 1)


def provenance(p: Param, status: dict[str, str]) -> str:
    """A param is synthetic if any input fell back to synthetic (or has not loaded yet)."""
    if any(status.get(d, "synthetic") == "synthetic" for d in p.deps):
        return "synthetic"
    return p.kind


# ---------- SQL generation (used for per-cell scores, LOD and ward views) ----------

def risk_sql(p: Param, col: str | None = None) -> str:
    c = col or p.key
    return f"(CASE WHEN {c} IS NOT NULL THEN LEAST(GREATEST(({c} - ({p.good}))::float8 / (({p.bad}) - ({p.good})), 0), 1) * 100 END)"


def _weighted(terms: list[tuple[str, float, str]]) -> str:
    if not terms:
        return "NULL"
    num = " + ".join(f"COALESCE({w} * {expr}, 0)" for expr, w, _ in terms)
    den = " + ".join(f"(CASE WHEN {nn} IS NOT NULL THEN {w} ELSE 0 END)" for _, w, nn in terms)
    return f"(({num}) / NULLIF({den}, 0))"


def score_update_sql(table: str = "grid", status: dict[str, str] | None = None) -> str:
    sets = []
    for cat in CATEGORIES:
        terms = [(risk_sql(p), p.weight, p.key) for p in PARAMS if p.cat == cat and p.weight > 0
                 and (status is None or provenance(p, status) != "synthetic")]
        sets.append(f"risk_{cat} = {_weighted(terms)}")
    overall = _weighted([(f"risk_{c}", w, f"risk_{c}") for c, (_, w) in CATEGORIES.items()])
    return f"UPDATE {table} SET {', '.join(sets)};\nUPDATE {table} SET risk_overall = {overall};"


def value_columns() -> list[str]:
    return [p.key for p in PARAMS] + list(SCORE_KEYS)


def lod_view_sql() -> str:
    cols = ", ".join(f"avg({c})::real AS {c}" for c in value_columns())
    return (
        "DROP MATERIALIZED VIEW IF EXISTS grid_lod;\n"
        f"CREATE MATERIALIZED VIEW grid_lod AS SELECT l.h3, l.geom, {cols} "
        "FROM grid JOIN lod_cells l ON l.h3 = grid.h3_lod GROUP BY l.h3, l.geom;\n"
        "CREATE UNIQUE INDEX ON grid_lod (h3); CREATE INDEX ON grid_lod USING gist (geom);"
    )


def ward_view_sql() -> str:
    cols = ", ".join(f"avg(g.{c})::real AS {c}" for c in value_columns())
    return (
        "DROP MATERIALIZED VIEW IF EXISTS ward_stats;\n"
        f"CREATE MATERIALIZED VIEW ward_stats AS SELECT w.id, w.name, count(g.h3) AS cells, "
        f"ST_Area(w.geom::geography) / 1e6 AS area_km2, {cols} "
        "FROM wards w LEFT JOIN grid g ON g.ward_id = w.id GROUP BY w.id, w.name, w.geom;\n"
        "CREATE UNIQUE INDEX ON ward_stats (id);"
    )
