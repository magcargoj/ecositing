"""Core Pydantic data models for EcoSiting."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from pydantic import BaseModel, Field


class PrioritySpeciesConfig(BaseModel):
    scientific_name: str
    common_name: str
    status: str = "Regional Priority"
    habitat: str = ""


class ScoringWeights(BaseModel):
    hydrology_wetlands: float = 30.0
    biodiversity_endemics: float = 30.0
    protected_lands: float = 20.0
    air_permits_grid: float = 20.0


class ScoringConfig(BaseModel):
    weights: ScoringWeights = Field(default_factory=ScoringWeights)


class SourcesConfig(BaseModel):
    osm_overpass: bool = True
    epa_echo: bool = True
    custom_sites_file: str | None = None
    cache_ttl_days: int = 7


class RegionSettings(BaseModel):
    id: str
    name: str
    description: str = ""
    bbox: list[float]  # [min_lon, min_lat, max_lon, max_lat]
    center: list[float]  # [lat, lon]
    default_zoom: int = 10
    analysis_buffer_km: float = 3.0
    proximity_buffer_km: float = 5.0
    downstream_trace_km: float = 15.0
    egrid_subregion: str = "SRVC"
    grid_water_liters_per_kwh: float = 2.1


class AIConfig(BaseModel):
    provider: str = "ollama"
    model: str = "qwen2.5:7b"
    ollama_host: str = "http://127.0.0.1:11434"
    max_pages_to_analyze: int = 12
    temperature: float = 0.1


class AppConfig(BaseModel):
    region: RegionSettings
    sources: SourcesConfig = Field(default_factory=SourcesConfig)
    scoring: ScoringConfig = Field(default_factory=ScoringConfig)
    ai: AIConfig = Field(default_factory=AIConfig)
    priority_species: list[PrioritySpeciesConfig] = Field(default_factory=list)


class SiteRecord(BaseModel):
    site_id: str
    name: str
    site_type: str = "existing_datacenter"
    status: str = "operational"
    operator: str = "Unknown"
    source: str = "custom"
    lat: float
    lon: float
    reported_acres: float | None = None
    geometry_geojson: dict[str, Any]
    notes: str = ""


class WatershedMetrics(BaseModel):
    huc12: str | None = None
    huc12_name: str | None = None
    huc8: str | None = None
    basin_name: str | None = None
    comid: str | None = None
    downstream_length_km: float = 0.0
    downstream_flowline_geojson: dict[str, Any] | None = None
    wetland_count: int = 0
    wetland_acres_in_buffer: float = 0.0
    wetland_by_type: dict[str, float] = Field(default_factory=dict)
    wetland_geometries_geojson: list[dict[str, Any]] = Field(default_factory=list)
    api_warnings: list[str] = Field(default_factory=list)


class SpeciesMatch(BaseModel):
    scientific_name: str
    common_name: str
    status: str
    habitat: str = ""
    observation_count: int = 0
    sources: list[str] = Field(default_factory=list)


class ObservationPoint(BaseModel):
    scientific_name: str
    common_name: str = ""
    lat: float
    lon: float
    source: str
    is_priority: bool = False
    is_threatened: bool = False


class BiodiversityMetrics(BaseModel):
    gbif_total_occurrences: int = 0
    gbif_unique_species: int = 0
    gbif_iucn_threatened_count: int = 0
    gbif_sensitive_taxa_count: int = 0
    inat_total_observations: int = 0
    inat_unique_species: int = 0
    inat_threatened_count: int = 0
    critical_habitat_species: list[str] = Field(default_factory=list)
    critical_habitat_overlap_acres: float = 0.0
    critical_habitat_geojson: list[dict[str, Any]] = Field(default_factory=list)
    priority_species_matches: list[SpeciesMatch] = Field(default_factory=list)
    sample_observation_points: list[ObservationPoint] = Field(default_factory=list)
    api_warnings: list[str] = Field(default_factory=list)


class ProtectedAreaInfo(BaseModel):
    name: str
    manager: str = "Unknown"
    designation: str = ""
    gap_status: str = ""
    distance_km: float = 0.0
    acres: float = 0.0


class ProtectedAreaMetrics(BaseModel):
    nearest_distance_km: float | None = None
    nearest_name: str | None = None
    areas_within_proximity: list[ProtectedAreaInfo] = Field(default_factory=list)
    protected_geometries_geojson: list[dict[str, Any]] = Field(default_factory=list)
    api_warnings: list[str] = Field(default_factory=list)


class RegulatoryFacility(BaseModel):
    registry_id: str = ""
    name: str
    distance_miles: float | None = None
    cwa_permit: bool = False
    caa_permit: bool = False
    in_noncompliance: bool = False
    qtrs_noncompliant: int = 0


class RegulatoryMetrics(BaseModel):
    echo_facility_count: int = 0
    cwa_facility_count: int = 0
    caa_facility_count: int = 0
    noncompliant_count: int = 0
    facilities: list[RegulatoryFacility] = Field(default_factory=list)
    egrid_subregion: str = "SRVC"
    egrid_subregion_name: str = ""
    egrid_co2_lb_per_mwh: float = 632.0
    egrid_clean_pct: float = 0.0
    egrid_fossil_pct: float = 0.0
    api_warnings: list[str] = Field(default_factory=list)


class PillarScore(BaseModel):
    key: str
    label: str
    score: float
    max_score: float
    rationale: list[str] = Field(default_factory=list)


class EcologicalScore(BaseModel):
    total_score: float
    risk_tier: str  # Low | Moderate | High | Critical
    pillars: list[PillarScore] = Field(default_factory=list)
    key_findings: list[str] = Field(default_factory=list)
    data_gaps: list[str] = Field(default_factory=list)
    mitigation_levers: list[str] = Field(default_factory=list)


class SiteAudit(BaseModel):
    site: SiteRecord
    buffer_km: float
    buffer_geojson: dict[str, Any]
    watershed: WatershedMetrics
    biodiversity: BiodiversityMetrics
    protected_areas: ProtectedAreaMetrics
    regulatory: RegulatoryMetrics
    score: EcologicalScore
    audited_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class CarbonFootprint(BaseModel):
    duration_seconds: float = 0.0
    energy_kwh: float = 0.0
    energy_wh: float = 0.0
    co2_kg: float = 0.0
    co2_grams: float = 0.0
    water_liters: float = 0.0
    water_ml: float = 0.0
    grid_water_liters_per_kwh: float = 2.1
    egrid_subregion: str = "SRVC"
    tracker_mode: str = "codecarbon_offline"
    recorded_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class CitedFact(BaseModel):
    value: str | float | int | None = None
    page: int | None = None
    quote: str = ""


class PermitExtraction(BaseModel):
    source_file: str
    total_pages: int = 0
    pages_analyzed: list[int] = Field(default_factory=list)
    project_name: str = "Unnamed Proposal"
    docket_or_permit_id: str | None = None
    applicant: str | None = None
    county: str | None = None
    parcel_ids: list[str] = Field(default_factory=list)
    hearing_or_deadline: CitedFact = Field(default_factory=CitedFact)
    total_acres: CitedFact = Field(default_factory=CitedFact)
    wetland_acres_total: CitedFact = Field(default_factory=CitedFact)
    wetland_fill_acres: CitedFact = Field(default_factory=CitedFact)
    proposed_load_mw: CitedFact = Field(default_factory=CitedFact)
    cooling_system_type: CitedFact = Field(default_factory=CitedFact)
    estimated_water_mgd: CitedFact = Field(default_factory=CitedFact)
    backup_diesel_generators: CitedFact = Field(default_factory=CitedFact)
    air_emissions_summary: CitedFact = Field(default_factory=CitedFact)
    stormwater_and_buffer_notes: CitedFact = Field(default_factory=CitedFact)
    noise_and_lighting_notes: CitedFact = Field(default_factory=CitedFact)
    ecological_red_flags: list[str] = Field(default_factory=list)
    missing_disclosures: list[str] = Field(default_factory=list)
    model_used: str = "ollama/qwen2.5:7b"
    extracted_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class PublicCommentBrief(BaseModel):
    project_name: str
    recipient_body: str
    written_comment_markdown: str
    spoken_script_2min: str
    word_count_spoken: int = 0
    estimated_speaking_seconds: int = 0
    model_used: str = "ollama/qwen2.5:7b"
    generated_at: str = Field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )
