"""Pydantic models. Field descriptions and examples feed the Swagger docs."""
from datetime import date, datetime, timedelta
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

Provenance = Literal["real", "derived", "synthetic"]
MAX_VERTICES = 5000


class Geometry(BaseModel):
    """GeoJSON geometry in WGS84 (lon, lat)."""

    type: Literal["Point", "Polygon", "MultiPolygon"]
    coordinates: list

    @field_validator("coordinates")
    @classmethod
    def _size(cls, v):
        n = str(v).count(",")
        if n > MAX_VERTICES * 2:
            raise ValueError(f"geometry too complex (max ~{MAX_VERTICES} vertices)")
        return v


class AnalyzeIn(BaseModel):
    geometry: Geometry = Field(description="Area of interest: a Point (buffered) or a Polygon/MultiPolygon.")
    buffer_m: int = Field(250, ge=25, le=2000, description="Radius around a Point, in metres. Ignored for polygons.")

    model_config = {
        "json_schema_extra": {
            "examples": [
                {"geometry": {"type": "Point", "coordinates": [77.6646, 12.9352]}, "buffer_m": 300},
                {"geometry": {"type": "Polygon", "coordinates": [[[77.615, 12.925], [77.640, 12.925],
                                                                   [77.640, 12.945], [77.615, 12.945], [77.615, 12.925]]]}},
            ]
        }
    }


class ObservationIn(BaseModel):
    indicator: Literal["lst", "subsidence"]
    longitude: float = Field(ge=-180, le=180, allow_inf_nan=False, strict=True)
    latitude: float = Field(ge=-90, le=90, allow_inf_nan=False, strict=True)
    value: float = Field(ge=-1000, le=1000, allow_inf_nan=False, strict=True)
    source: str = Field(min_length=1, max_length=120)
    date: date
    provenance: Literal["observed", "synthetic"]

    @model_validator(mode="after")
    def valid_observation(self):
        if self.indicator == "lst" and not -90 <= self.value <= 90:
            raise ValueError("Surface temperature must be between -90 and 90 degrees Celsius.")
        self.source = self.source.strip()
        if not self.source:
            raise ValueError("Observation source is required.")
        return self


class ScenarioAnalyzeIn(AnalyzeIn):
    observations: list[ObservationIn] = Field(min_length=1, max_length=200)


class ScenarioSummary(BaseModel):
    uploaded: int
    matched: int
    affected: int
    baseline_score: float | None
    synthetic: int


class SatelliteRequestIn(AnalyzeIn):
    mode: Literal["latest", "archive"]
    resolution_tiers: list[Literal["mid", "high"]] = Field(default_factory=lambda: ["mid", "high"], min_length=1, max_length=2)
    start_date: date | None = None
    end_date: date | None = None
    request_key: UUID = Field(description="Client-generated idempotency key. Retry with the same key to get the same request.")

    @field_validator("resolution_tiers")
    @classmethod
    def distinct_tiers(cls, value):
        if len(set(value)) != len(value):
            raise ValueError("Resolution tiers must be distinct")
        return value

    @model_validator(mode="after")
    def validate_dates(self):
        if self.mode == "latest":
            if self.start_date is not None or self.end_date is not None:
                raise ValueError("Latest request cannot include dates")
        elif self.start_date is None or self.end_date is None:
            raise ValueError("Archive request requires start and end dates")
        elif self.start_date > self.end_date:
            raise ValueError("Start date must be on or before end date")
        elif self.end_date > date.today():
            raise ValueError("Archive dates cannot be in the future")
        elif self.end_date - self.start_date > timedelta(days=365):
            raise ValueError("Archive range cannot exceed one year")
        return self


class SatelliteRequestOut(BaseModel):
    id: UUID
    requested_at: datetime
    mode: Literal["latest", "archive"]
    status: Literal["recorded"]


class SourceEvidence(BaseModel):
    label: str
    source: str
    url: str
    loaded_at: datetime | None = None
    note: str = ""


class ParamResult(BaseModel):
    key: str
    label: str
    unit: str
    value: float | None = Field(description="Aggregated over the area (mean, min or max as defined per parameter).")
    display: str = Field(description="Human-readable value with unit.")
    score: float | None = Field(description="Risk 0–100 (null for informational parameters).")
    grade: str | None = Field(description="A (very low) … E (very high).")
    level: str | None
    provenance: Provenance
    hint: str
    sources: list[SourceEvidence] = Field(default_factory=list)
    aggregation: str | None = None
    derivation: str | None = None
    session_input: bool = False


class CategoryResult(BaseModel):
    key: str
    label: str
    weight: float
    score: float | None
    grade: str | None
    level: str | None
    params: list[ParamResult]


class Highlight(BaseModel):
    session_input: bool = False
    derivation: str | None = None
    key: str
    text: str
    score: float | None = None
    provenance: Provenance


class Overall(BaseModel):
    score: float | None
    grade: str | None
    level: str | None
    peak: float | None = Field(description="Highest single-cell overall risk inside the area.")


class AoiInfo(BaseModel):
    type: str
    area_km2: float
    covered_km2: float | None = None
    coverage_pct: float | None = None
    centroid: tuple[float, float]
    cells: int
    buffer_m: int | None
    wards: list[str]


class Facility(BaseModel):
    name: str | None
    distance_m: float


class FeatureSummary(BaseModel):
    buildings: int
    encroaching_buildings: int
    lakes: list[dict]
    lost_lakes: list[dict]
    drains_km: float
    hotspots: int
    nearest_hospital: Facility | None
    nearest_fire_station: Facility | None


class Report(BaseModel):
    id: str = Field(description="Stable hash of the request; same area and data version -> same id.")
    aoi: AoiInfo
    overall: Overall
    categories: list[CategoryResult]
    highlights: list[Highlight]
    features: FeatureSummary
    provenance: dict[str, int] = Field(description="Count of parameters by provenance.")
    data_version: str
    model_version: str | None = None
    data_updated_at: datetime | None = None
    generated_at: datetime
    cached: bool = False
    took_ms: float = 0
    scenario: ScenarioSummary | None = None


class SnapshotSummary(BaseModel):
    id: UUID
    created_at: datetime
    data_version: str
    area_km2: float
    wards: list[str]
    overall_score: float | None


class SnapshotIn(AnalyzeIn):
    parameter_weights: dict[str, Annotated[float, Field(ge=0, le=10, multiple_of=0.5)]] = Field(default_factory=dict, max_length=64)
    expected_data_version: str = Field(min_length=1, description="Data version of the report visible when Save was selected.")


class SnapshotDetail(BaseModel):
    id: UUID
    created_at: datetime
    geometry: Geometry | None
    buffer_m: int | None
    report: Report


class WeatherOut(BaseModel):
    fetched_at: datetime = Field(description="Time GeoRisk fetched this forecast; not the model issue time.")
    rain_next_24h_mm: float
    peak_gust_next_72h_kmh: float
    thunderstorm_next_72h: bool
    cloud_cover_next_24h_pct: float = Field(description="Mean forecast cloud cover for next 24 hours; not cloud cover measured in satellite imagery.")
    source: Literal["Open-Meteo"]


class ParamOut(BaseModel):
    key: str
    label: str
    unit: str
    category: str
    category_label: str
    hint: str
    weight: float
    good: float | None
    bad: float | None
    ramp: str
    provenance: Provenance
    sources: list[str]
    domain: tuple[float | None, float | None] = Field(description="City-wide 2nd–98th percentile, for legends.")
    derivation: str | None = None


class DatasetOut(BaseModel):
    key: str
    label: str
    source: str
    url: str
    status: str
    provenance: Provenance | None
    rows: int
    seconds: float | None
    message: str | None
    backend: str | None
    note: str
    derivation: str | None = None
    updated_at: datetime | None


class LayerOut(BaseModel):
    kind: str
    label: str
    geometry: str
    count: int
    provenance: Provenance | None
    minzoom: int


class WardHit(BaseModel):
    id: int
    name: str
    center: tuple[float, float]
    bbox: tuple[float, float, float, float]


class FeaturesIn(BaseModel):
    kind: str = Field(pattern=r"^[a-z_]{2,32}$", examples=["lake"])
    source_type: Provenance = "real"
    replace: bool = Field(True, description="Delete existing features of this kind first.")
    features: dict = Field(description="GeoJSON FeatureCollection (WGS84).")


class GridValue(BaseModel):
    h3: str = Field(examples=["8a61892a4d9ffff"])
    value: float | None


class GridIn(BaseModel):
    param: str = Field(examples=["subsidence"])
    source_type: Provenance = "real"
    dataset: str | None = Field(None, description="Dataset whose provenance to update (defaults to the param's first input).")
    values: list[GridValue] = Field(max_length=200_000)


class IngestOut(BaseModel):
    updated: int
    data_version: str
    message: str


class Health(BaseModel):
    status: Literal["ok", "degraded"]
    db: bool
    redis: bool
    ready: bool = Field(description="True once the ETL has populated the grid.")
    data_version: str
