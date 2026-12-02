"""Tests for transparent scoring rubric, footprint self-audit, briefs, and static atlas."""

from __future__ import annotations

import json
import time
from pathlib import Path

from shapely.geometry import Point

from ecositing.config import load_config
from ecositing.ecology.geo_utils import make_metric_buffer, shapely_to_geojson
from ecositing.metrics.carbon import track_footprint
from ecositing.models import (
    BiodiversityMetrics,
    ProtectedAreaInfo,
    ProtectedAreaMetrics,
    RegulatoryMetrics,
    SiteAudit,
    SiteRecord,
    SpeciesMatch,
    WatershedMetrics,
)
from ecositing.reports.brief_builder import write_site_briefs
from ecositing.scoring.rubric import score_site_audit
from ecositing.web.atlas_builder import build_static_atlas


def _make_sample_audit(high_sensitivity: bool = True) -> SiteAudit:
    pt = Point(-78.278, 34.045)
    site = SiteRecord(
        site_id="sample-site",
        name="Sample Brunswick Site",
        site_type="proposed_datacenter",
        status="proposed",
        lat=34.045,
        lon=-78.278,
        reported_acres=600.0 if high_sensitivity else 20.0,
        geometry_geojson=shapely_to_geojson(pt),
    )
    watershed = WatershedMetrics(
        huc12="030402060101",
        huc12_name="Green Swamp Headwaters",
        huc8="03040206",
        basin_name="Waccamaw",
        downstream_length_km=12.5 if high_sensitivity else 0.0,
        wetland_count=18 if high_sensitivity else 0,
        wetland_acres_in_buffer=640.0 if high_sensitivity else 0.0,
        wetland_by_type={"Freshwater Forested/Shrub Wetland": 520.0} if high_sensitivity else {},
    )
    biodiversity = BiodiversityMetrics(
        gbif_total_occurrences=540 if high_sensitivity else 10,
        gbif_unique_species=185 if high_sensitivity else 5,
        gbif_iucn_threatened_count=3 if high_sensitivity else 0,
        inat_total_observations=80 if high_sensitivity else 2,
        inat_unique_species=45 if high_sensitivity else 2,
        critical_habitat_species=["Red-cockaded Woodpecker"] if high_sensitivity else [],
        critical_habitat_overlap_acres=40.0 if high_sensitivity else 0.0,
        priority_species_matches=[
            SpeciesMatch(
                scientific_name="Dionaea muscipula",
                common_name="Venus Flytrap",
                status="IUCN Vulnerable",
                habitat="Wet longleaf savannas",
                observation_count=12,
                sources=["GBIF (9)", "iNaturalist (3)"],
            )
        ]
        if high_sensitivity
        else [],
    )
    protected = ProtectedAreaMetrics(
        nearest_distance_km=0.35 if high_sensitivity else None,
        nearest_name="Green Swamp Preserve" if high_sensitivity else None,
        areas_within_proximity=[
            ProtectedAreaInfo(
                name="Green Swamp Preserve",
                manager="The Nature Conservancy",
                distance_km=0.35,
                acres=17000,
            )
        ]
        if high_sensitivity
        else [],
    )
    regulatory = RegulatoryMetrics(
        echo_facility_count=6 if high_sensitivity else 0,
        cwa_facility_count=3 if high_sensitivity else 0,
        caa_facility_count=2 if high_sensitivity else 0,
        noncompliant_count=1 if high_sensitivity else 0,
        egrid_subregion="SRVC",
        egrid_subregion_name="SERC Virginia/Carolina",
        egrid_co2_lb_per_mwh=632.0,
        egrid_clean_pct=42.5,
        egrid_fossil_pct=57.5,
    )
    score = score_site_audit(site, watershed, biodiversity, protected, regulatory)
    return SiteAudit(
        site=site,
        buffer_km=3.0,
        buffer_geojson=shapely_to_geojson(make_metric_buffer(pt, 3.0)),
        watershed=watershed,
        biodiversity=biodiversity,
        protected_areas=protected,
        regulatory=regulatory,
        score=score,
    )


def test_scoring_bounds_and_tiers() -> None:
    high_audit = _make_sample_audit(high_sensitivity=True)
    low_audit = _make_sample_audit(high_sensitivity=False)

    assert 0.0 <= high_audit.score.total_score <= 100.0
    assert 0.0 <= low_audit.score.total_score <= 100.0
    assert high_audit.score.total_score > low_audit.score.total_score
    assert high_audit.score.risk_tier in {"High", "Critical"}
    assert low_audit.score.risk_tier == "Low"
    assert len(high_audit.score.data_gaps) >= 3
    assert len(high_audit.score.mitigation_levers) >= 3


def test_footprint_tracker_and_outputs(tmp_path) -> None:
    config, _ = load_config(Path(__file__).resolve().parent.parent / "configs" / "brunswick_nc.yaml")

    with track_footprint(
        egrid_subregion=config.region.egrid_subregion,
        grid_water_liters_per_kwh=config.region.grid_water_liters_per_kwh,
    ) as fp:
        time.sleep(0.05)

    assert fp.energy_wh > 0
    assert fp.co2_grams > 0
    assert fp.water_ml > 0

    audit = _make_sample_audit(high_sensitivity=True)
    briefs = write_site_briefs([audit], config, tmp_path, footprint=fp)
    assert len(briefs) == 1
    brief_text = briefs[0].read_text(encoding="utf-8")
    assert "Venus Flytrap" in brief_text
    assert "Green Swamp Preserve" in brief_text
    assert "mL H2O" in brief_text

    atlas_paths = build_static_atlas([audit], config, tmp_path, footprint=fp)
    assert atlas_paths["index_html"].exists()
    assert "EcoSiting Public Atlas" in atlas_paths["index_html"].read_text(encoding="utf-8")

    fc = json.loads(atlas_paths["sites_geojson"].read_text(encoding="utf-8"))
    assert fc["type"] == "FeatureCollection"
    assert len(fc["features"]) == 1
    assert fc["features"][0]["properties"]["priority_species_count"] == 1
