"""End-to-end site and region ecological auditing pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Callable

import httpx

from ecositing.cache import ResponseCache
from ecositing.ecology.biodiversity import enrich_biodiversity
from ecositing.ecology.geo_utils import (
    geojson_to_shapely,
    make_metric_buffer,
    shapely_to_geojson,
)
from ecositing.ecology.grid_context import get_egrid_context
from ecositing.ecology.protected_areas import enrich_protected_areas
from ecositing.ecology.watershed import enrich_watershed
from ecositing.ingest.epa_echo import fetch_echo_facilities
from ecositing.ingest.sites import discover_sites
from ecositing.models import (
    AppConfig,
    RegulatoryMetrics,
    SiteAudit,
    SiteRecord,
)
from ecositing.scoring.rubric import score_site_audit

KM_TO_MILES = 0.621371
USER_AGENT = "EcoSiting/0.1.0 (open-source public-interest environmental atlas)"


def audit_single_site(
    site: SiteRecord,
    config: AppConfig,
    cache: ResponseCache,
    client: httpx.Client | None = None,
) -> SiteAudit:
    """Run full watershed, biodiversity, protected-area, regulatory, and scoring audit for one site."""
    own_client = client is None
    http = client or httpx.Client(timeout=30.0, headers={"User-Agent": USER_AGENT})
    try:
        site_geom = geojson_to_shapely(site.geometry_geojson)
        analysis_buffer = make_metric_buffer(site_geom, config.region.analysis_buffer_km)
        proximity_buffer = make_metric_buffer(site_geom, config.region.proximity_buffer_km)

        watershed = enrich_watershed(
            lat=site.lat,
            lon=site.lon,
            buffer_poly=analysis_buffer,
            downstream_trace_km=config.region.downstream_trace_km,
            cache=cache,
            client=http,
        )

        biodiversity = enrich_biodiversity(
            buffer_poly=analysis_buffer,
            priority_species=config.priority_species,
            cache=cache,
            client=http,
        )

        protected_areas = enrich_protected_areas(
            site_geom=site_geom,
            proximity_poly=proximity_buffer,
            cache=cache,
            client=http,
        )

        egrid = get_egrid_context(config.region.egrid_subregion)
        echo_facilities = []
        echo_warnings: list[str] = []
        if config.sources.epa_echo:
            echo_facilities, echo_warnings = fetch_echo_facilities(
                lat=site.lat,
                lon=site.lon,
                radius_miles=config.region.proximity_buffer_km * KM_TO_MILES,
                cache=cache,
                client=http,
            )

        regulatory = RegulatoryMetrics(
            echo_facility_count=len(echo_facilities),
            cwa_facility_count=sum(1 for f in echo_facilities if f.cwa_permit),
            caa_facility_count=sum(1 for f in echo_facilities if f.caa_permit),
            noncompliant_count=sum(1 for f in echo_facilities if f.in_noncompliance),
            facilities=echo_facilities[:20],
            egrid_subregion=egrid.code,
            egrid_subregion_name=egrid.name,
            egrid_co2_lb_per_mwh=egrid.co2_lb_per_mwh,
            egrid_clean_pct=egrid.clean_pct,
            egrid_fossil_pct=egrid.fossil_pct,
            api_warnings=echo_warnings,
        )

        score = score_site_audit(
            site=site,
            watershed=watershed,
            biodiversity=biodiversity,
            protected_areas=protected_areas,
            regulatory=regulatory,
            weights=config.scoring.weights,
        )

        return SiteAudit(
            site=site,
            buffer_km=config.region.analysis_buffer_km,
            buffer_geojson=shapely_to_geojson(analysis_buffer),
            watershed=watershed,
            biodiversity=biodiversity,
            protected_areas=protected_areas,
            regulatory=regulatory,
            score=score,
        )
    finally:
        if own_client:
            http.close()


def run_region_audit(
    config: AppConfig,
    repo_root: Path,
    cache: ResponseCache,
    extra_sites: list[SiteRecord] | None = None,
    progress_cb: Callable[[int, int, str], None] | None = None,
    client: httpx.Client | None = None,
) -> tuple[list[SiteAudit], list[str]]:
    """Discover all sites in the configured region and run ecological audits on each."""
    own_client = client is None
    http = client or httpx.Client(timeout=30.0, headers={"User-Agent": USER_AGENT})
    try:
        sites, discovery_warnings = discover_sites(config, repo_root, cache, client=http)
        if extra_sites:
            existing_ids = {s.site_id for s in sites}
            for s in extra_sites:
                if s.site_id not in existing_ids:
                    sites.append(s)

        audits: list[SiteAudit] = []
        total = len(sites)
        for idx, site in enumerate(sites, start=1):
            if progress_cb:
                progress_cb(idx, total, site.name)
            audits.append(audit_single_site(site, config, cache, client=http))

        # Sort highest ecological sensitivity first
        audits.sort(key=lambda a: a.score.total_score, reverse=True)
        return audits, discovery_warnings
    finally:
        if own_client:
            http.close()
