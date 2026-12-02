"""Biodiversity enrichment via USFWS Critical Habitat, GBIF, and iNaturalist."""

from __future__ import annotations

from typing import Any

import httpx
from shapely.geometry import Point, Polygon

from ecositing.cache import ResponseCache
from ecositing.ecology.geo_utils import (
    arcgis_feature_to_shapely,
    geometry_area_acres,
    shapely_to_geojson,
    to_gbif_wkt,
)
from ecositing.models import (
    BiodiversityMetrics,
    ObservationPoint,
    PrioritySpeciesConfig,
    SpeciesMatch,
)

CRITHAB_URLS = [
    "https://services.arcgis.com/QVQQXLsXS8pxaRaK/arcgis/rest/services/USFWS_Critical_Habitat/FeatureServer/0/query",
    "https://ecos.fws.gov/arcgis/rest/services/ecos_crithab/usfwsCriticalHabitat/MapServer/0/query",
]
GBIF_OCC_URL = "https://api.gbif.org/v1/occurrence/search"
INAT_OBS_URL = "https://api.inaturalist.org/v1/observations"

SENSITIVE_CLASSES = {"Amphibia", "Reptilia", "Actinopterygii", "Bivalvia", "Liliopsida"}
THREATENED_IUCN = {"CR", "EN", "VU"}

USER_AGENT = "EcoSiting/0.1.0 (open-source public-interest environmental atlas)"


def _query_critical_habitat(
    buffer_poly: Polygon,
    cache: ResponseCache,
    http: httpx.Client,
) -> tuple[list[str], float, list[dict[str, Any]], list[str]]:
    minx, miny, maxx, maxy = buffer_poly.bounds
    key_params = {"bbox": [round(x, 4) for x in (minx, miny, maxx, maxy)]}
    cached = cache.get("usfws_crithab", "habitat", key_params)
    warnings: list[str] = []

    raw_features: list[dict[str, Any]] | None = cached
    if raw_features is None:
        params = {
            "geometry": f"{minx},{miny},{maxx},{maxy}",
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "outSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "*",
            "returnGeometry": "true",
            "resultRecordCount": 50,
            "f": "geojson",
        }
        for url in CRITHAB_URLS:
            try:
                resp = http.get(url, params=params)
                resp.raise_for_status()
                payload = resp.json()
                if "error" in payload:
                    warnings.append(f"Critical Habitat endpoint {url} error: {payload['error']}")
                    continue
                raw_features = payload.get("features") or []
                cache.set("usfws_crithab", "habitat", raw_features, key_params)
                break
            except Exception as exc:
                warnings.append(f"Critical Habitat endpoint {url} failed: {exc}")

    if not raw_features:
        return [], 0.0, [], warnings

    species_names: set[str] = set()
    total_acres = 0.0
    geoms: list[dict[str, Any]] = []
    for feat in raw_features:
        props = feat.get("properties") or {}
        geom = arcgis_feature_to_shapely(feat)
        if geom is None or geom.is_empty:
            continue
        inter = geom.intersection(buffer_poly)
        if inter.is_empty:
            continue
        acres = geometry_area_acres(inter)
        name = (
            props.get("COMNAME")
            or props.get("comname")
            or props.get("SCINAME")
            or props.get("sciname")
            or "Federally Listed Species"
        )
        species_names.add(str(name))
        total_acres += acres
        geoms.append(
            {
                "type": "Feature",
                "properties": {"species": str(name), "acres": round(acres, 2)},
                "geometry": shapely_to_geojson(inter.simplify(0.0003, preserve_topology=True)),
            }
        )
    return sorted(species_names), round(total_acres, 2), geoms, warnings


def _query_gbif(
    buffer_poly: Polygon,
    priority_species: list[PrioritySpeciesConfig],
    cache: ResponseCache,
    http: httpx.Client,
) -> tuple[int, int, int, int, dict[str, int], list[ObservationPoint], list[str]]:
    wkt = to_gbif_wkt(buffer_poly)
    key_params = {"wkt": wkt}
    cached = cache.get("gbif", "summary_and_priority", key_params)
    warnings: list[str] = []

    if cached is not None:
        obs_pts = [ObservationPoint.model_validate(pt) for pt in cached.get("obs_points", [])]
        return (
            int(cached.get("total", 0)),
            int(cached.get("unique_species", 0)),
            int(cached.get("iucn_threatened", 0)),
            int(cached.get("sensitive_taxa", 0)),
            dict(cached.get("priority_counts", {})),
            obs_pts,
            warnings,
        )

    total = 0
    unique_species = 0
    iucn_threatened = 0
    sensitive_taxa = 0
    priority_counts: dict[str, int] = {}
    obs_points: list[ObservationPoint] = []

    try:
        # 1. Faceted polygon query for accurate unique species richness + sample records
        resp = http.get(
            GBIF_OCC_URL,
            params={
                "geometry": wkt,
                "hasCoordinate": "true",
                "occurrenceStatus": "PRESENT",
                "facet": "speciesKey",
                "facetLimit": 500,
                "limit": 100,
            },
        )
        resp.raise_for_status()
        payload = resp.json()
        total = int(payload.get("count") or 0)
        facets = payload.get("facets") or []
        if facets:
            unique_species = len(facets[0].get("counts") or [])

        results = payload.get("results") or []
        seen_species: set[str] = set()
        for rec in results:
            sp = rec.get("species") or rec.get("scientificName") or ""
            if sp:
                seen_species.add(str(sp))
            iucn = str(rec.get("iucnRedListCategory") or "").upper()
            if iucn in THREATENED_IUCN:
                iucn_threatened += 1
            if str(rec.get("class") or "") in SENSITIVE_CLASSES:
                sensitive_taxa += 1
            lat = rec.get("decimalLatitude")
            lon = rec.get("decimalLongitude")
            if lat is not None and lon is not None and len(obs_points) < 25:
                obs_points.append(
                    ObservationPoint(
                        scientific_name=str(sp or "Unknown"),
                        common_name=str(rec.get("vernacularName") or ""),
                        lat=round(float(lat), 5),
                        lon=round(float(lon), 5),
                        source="GBIF",
                        is_priority=False,
                        is_threatened=iucn in THREATENED_IUCN,
                    )
                )
        if unique_species == 0:
            unique_species = len(seen_species)

        # 2. Targeted presence checks for every species on the regional Priority Watchlist
        for ps in priority_species:
            try:
                p_resp = http.get(
                    GBIF_OCC_URL,
                    params={
                        "geometry": wkt,
                        "scientificName": ps.scientific_name,
                        "hasCoordinate": "true",
                        "occurrenceStatus": "PRESENT",
                        "limit": 5,
                    },
                )
                p_resp.raise_for_status()
                p_data = p_resp.json()
                p_count = int(p_data.get("count") or 0)
                if p_count > 0:
                    priority_counts[ps.scientific_name] = p_count
                    for rec in (p_data.get("results") or [])[:3]:
                        lat = rec.get("decimalLatitude")
                        lon = rec.get("decimalLongitude")
                        if lat is not None and lon is not None:
                            obs_points.append(
                                ObservationPoint(
                                    scientific_name=ps.scientific_name,
                                    common_name=ps.common_name,
                                    lat=round(float(lat), 5),
                                    lon=round(float(lon), 5),
                                    source="GBIF",
                                    is_priority=True,
                                    is_threatened=True,
                                )
                            )
            except Exception as exc:
                warnings.append(f"GBIF priority check ({ps.scientific_name}) warning: {exc}")

        cache.set(
            "gbif",
            "summary_and_priority",
            {
                "total": total,
                "unique_species": unique_species,
                "iucn_threatened": iucn_threatened,
                "sensitive_taxa": sensitive_taxa,
                "priority_counts": priority_counts,
                "obs_points": [pt.model_dump() for pt in obs_points],
            },
            key_params,
        )
    except Exception as exc:
        warnings.append(f"GBIF polygon query warning: {exc}")

    return total, unique_species, iucn_threatened, sensitive_taxa, priority_counts, obs_points, warnings


def _query_inaturalist(
    buffer_poly: Polygon,
    priority_species: list[PrioritySpeciesConfig],
    cache: ResponseCache,
    http: httpx.Client,
) -> tuple[int, int, int, dict[str, int], list[ObservationPoint], list[str]]:
    minx, miny, maxx, maxy = buffer_poly.bounds
    key_params = {"bbox": [round(x, 4) for x in (minx, miny, maxx, maxy)]}
    cached = cache.get("inaturalist", "observations", key_params)
    warnings: list[str] = []

    raw_results: list[dict[str, Any]] | None = cached
    if raw_results is None:
        try:
            resp = http.get(
                INAT_OBS_URL,
                params={
                    "swlat": round(miny, 5),
                    "swlng": round(minx, 5),
                    "nelat": round(maxy, 5),
                    "nelng": round(maxx, 5),
                    "verifiable": "true",
                    "per_page": 200,
                },
            )
            resp.raise_for_status()
            raw_results = resp.json().get("results") or []
            cache.set("inaturalist", "observations", raw_results, key_params)
        except Exception as exc:
            warnings.append(f"iNaturalist query warning: {exc}")
            return 0, 0, 0, {}, [], warnings

    priority_lookup = {ps.scientific_name.lower(): ps for ps in priority_species}
    priority_counts: dict[str, int] = {}
    unique_species: set[str] = set()
    obs_points: list[ObservationPoint] = []
    total_in_poly = 0
    threatened_count = 0

    for obs in raw_results:
        loc = obs.get("location")
        if not loc or "," not in str(loc):
            continue
        try:
            lat_s, lon_s = str(loc).split(",", 1)
            lat, lon = float(lat_s), float(lon_s)
        except ValueError:
            continue
        if not buffer_poly.contains(Point(lon, lat)):
            continue

        total_in_poly += 1
        taxon = obs.get("taxon") or {}
        sci_name = str(taxon.get("name") or "")
        common_name = str(taxon.get("preferred_common_name") or "")
        is_threatened = bool(taxon.get("threatened"))
        if sci_name:
            unique_species.add(sci_name)
        if is_threatened:
            threatened_count += 1

        matched_ps = priority_lookup.get(sci_name.lower())
        if matched_ps:
            priority_counts[matched_ps.scientific_name] = (
                priority_counts.get(matched_ps.scientific_name, 0) + 1
            )

        if matched_ps or is_threatened or len(obs_points) < 20:
            obs_points.append(
                ObservationPoint(
                    scientific_name=sci_name or "Unknown",
                    common_name=common_name,
                    lat=round(lat, 5),
                    lon=round(lon, 5),
                    source="iNaturalist",
                    is_priority=matched_ps is not None,
                    is_threatened=is_threatened,
                )
            )

    return total_in_poly, len(unique_species), threatened_count, priority_counts, obs_points, warnings


def enrich_biodiversity(
    buffer_poly: Polygon,
    priority_species: list[PrioritySpeciesConfig],
    cache: ResponseCache,
    client: httpx.Client | None = None,
) -> BiodiversityMetrics:
    """Enrich site buffer with USFWS Critical Habitat, GBIF, and iNaturalist biodiversity data."""
    own_client = client is None
    http = client or httpx.Client(timeout=30.0, headers={"User-Agent": USER_AGENT})
    warnings: list[str] = []

    try:
        ch_species, ch_acres, ch_geoms, w1 = _query_critical_habitat(buffer_poly, cache, http)
        warnings.extend(w1)

        (
            gbif_total,
            gbif_unique,
            gbif_iucn,
            gbif_sensitive,
            gbif_prio,
            gbif_pts,
            w2,
        ) = _query_gbif(buffer_poly, priority_species, cache, http)
        warnings.extend(w2)

        inat_total, inat_unique, inat_threat, inat_prio, inat_pts, w3 = _query_inaturalist(
            buffer_poly, priority_species, cache, http
        )
        warnings.extend(w3)
    finally:
        if own_client:
            http.close()

    # Merge priority species matches across GBIF and iNaturalist
    matches: list[SpeciesMatch] = []
    for ps in priority_species:
        g_cnt = gbif_prio.get(ps.scientific_name, 0)
        i_cnt = inat_prio.get(ps.scientific_name, 0)
        if g_cnt + i_cnt > 0:
            sources = []
            if g_cnt > 0:
                sources.append(f"GBIF ({g_cnt})")
            if i_cnt > 0:
                sources.append(f"iNaturalist ({i_cnt})")
            matches.append(
                SpeciesMatch(
                    scientific_name=ps.scientific_name,
                    common_name=ps.common_name,
                    status=ps.status,
                    habitat=ps.habitat,
                    observation_count=g_cnt + i_cnt,
                    sources=sources,
                )
            )

    # Prioritize rare/priority observation pins on the map
    combined_pts = sorted(
        gbif_pts + inat_pts,
        key=lambda p: (not p.is_priority, not p.is_threatened),
    )[:40]

    return BiodiversityMetrics(
        gbif_total_occurrences=gbif_total,
        gbif_unique_species=gbif_unique,
        gbif_iucn_threatened_count=gbif_iucn,
        gbif_sensitive_taxa_count=gbif_sensitive,
        inat_total_observations=inat_total,
        inat_unique_species=inat_unique,
        inat_threatened_count=inat_threat,
        critical_habitat_species=ch_species,
        critical_habitat_overlap_acres=ch_acres,
        critical_habitat_geojson=ch_geoms,
        priority_species_matches=matches,
        sample_observation_points=combined_pts,
        api_warnings=warnings,
    )
