"""Site discovery from custom GeoJSON files and OpenStreetMap Overpass API."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
from shapely.geometry import Point, Polygon

from ecositing.cache import ResponseCache
from ecositing.ecology.geo_utils import (
    geojson_to_shapely,
    geometry_area_acres,
    geometry_distance_km,
    shapely_to_geojson,
)
from ecositing.models import AppConfig, SiteRecord

OVERPASS_URLS = [
    "https://overpass-api.de/api/interpreter",
    "https://overpass.kumi.systems/api/interpreter",
]

USER_AGENT = "EcoSiting/0.1.0 (open-source public-interest environmental atlas)"


def slugify(value: str) -> str:
    slug = re.sub(r"[^a-zA-Z0-9]+", "-", value.strip().lower()).strip("-")
    return slug[:64] or "site"


def load_custom_sites(geojson_path: Path) -> list[SiteRecord]:
    """Load community-tracked proposed or benchmark sites from a GeoJSON file."""
    if not geojson_path.exists():
        return []

    with geojson_path.open("r", encoding="utf-8") as fh:
        fc = json.load(fh)

    sites: list[SiteRecord] = []
    for idx, feat in enumerate(fc.get("features", [])):
        props = feat.get("properties") or {}
        geom_raw = feat.get("geometry")
        if not geom_raw:
            continue
        geom = geojson_to_shapely(geom_raw)
        centroid = geom.centroid
        name = str(props.get("name") or f"Custom Site {idx + 1}")
        site_id = str(props.get("site_id") or slugify(name))
        acres = props.get("reported_acres")
        if acres is None and geom.geom_type in {"Polygon", "MultiPolygon"}:
            acres = round(geometry_area_acres(geom), 2)
        sites.append(
            SiteRecord(
                site_id=site_id,
                name=name,
                site_type=str(props.get("site_type") or "proposed_datacenter"),
                status=str(props.get("status") or "proposed"),
                operator=str(props.get("operator") or "Unknown"),
                source="custom_geojson",
                lat=round(float(centroid.y), 6),
                lon=round(float(centroid.x), 6),
                reported_acres=float(acres) if acres is not None else None,
                geometry_geojson=shapely_to_geojson(geom),
                notes=str(props.get("notes") or ""),
            )
        )
    return sites


def fetch_osm_datacenters(
    bbox: list[float],
    cache: ResponseCache,
    client: httpx.Client | None = None,
) -> tuple[list[SiteRecord], list[str]]:
    """Query OpenStreetMap Overpass API for mapped data centers inside bbox."""
    min_lon, min_lat, max_lon, max_lat = bbox
    # Overpass bbox order is (south, west, north, east)
    query = f"""
    [out:json][timeout:25];
    (
      node["telecom"="data_center"]({min_lat},{min_lon},{max_lat},{max_lon});
      way["telecom"="data_center"]({min_lat},{min_lon},{max_lat},{max_lon});
      relation["telecom"="data_center"]({min_lat},{min_lon},{max_lat},{max_lon});
      node["building"="data_centre"]({min_lat},{min_lon},{max_lat},{max_lon});
      way["building"="data_centre"]({min_lat},{min_lon},{max_lat},{max_lon});
      node["building"="data_center"]({min_lat},{min_lon},{max_lat},{max_lon});
      way["building"="data_center"]({min_lat},{min_lon},{max_lat},{max_lon});
    );
    out body geom;
    """
    cache_params = {"bbox": [round(x, 4) for x in bbox]}
    cached = cache.get("osm_overpass", "datacenters", cache_params)
    warnings: list[str] = []

    data: dict[str, Any] | None = cached
    if data is None:
        own_client = client is None
        http = client or httpx.Client(timeout=30.0, headers={"User-Agent": USER_AGENT})
        try:
            for url in OVERPASS_URLS:
                try:
                    resp = http.post(url, data={"data": query})
                    resp.raise_for_status()
                    data = resp.json()
                    cache.set("osm_overpass", "datacenters", data, cache_params)
                    break
                except Exception as exc:
                    warnings.append(f"Overpass endpoint {url} failed: {exc}")
        finally:
            if own_client:
                http.close()

    if not data:
        return [], warnings

    sites: list[SiteRecord] = []
    for elem in data.get("elements", []):
        tags = elem.get("tags") or {}
        elem_type = elem.get("type", "node")
        elem_id = elem.get("id", "0")
        geom = None

        if elem_type == "node" and "lat" in elem and "lon" in elem:
            geom = Point(float(elem["lon"]), float(elem["lat"]))
        elif "geometry" in elem and len(elem["geometry"]) >= 3:
            coords = [(float(pt["lon"]), float(pt["lat"])) for pt in elem["geometry"]]
            if coords[0] != coords[-1]:
                coords.append(coords[0])
            try:
                poly = Polygon(coords)
                geom = poly if poly.is_valid else poly.buffer(0)
            except Exception:
                geom = Point(coords[0][0], coords[0][1])
        elif "center" in elem:
            geom = Point(float(elem["center"]["lon"]), float(elem["center"]["lat"]))

        if geom is None or geom.is_empty:
            continue

        centroid = geom.centroid
        name = tags.get("name") or tags.get("operator") or f"OSM Data Center ({elem_type}/{elem_id})"
        acres = round(geometry_area_acres(geom), 2) if geom.geom_type in {"Polygon", "MultiPolygon"} else None
        sites.append(
            SiteRecord(
                site_id=f"osm-{elem_type}-{elem_id}",
                name=str(name),
                site_type="existing_datacenter",
                status="operational",
                operator=str(tags.get("operator") or "Unknown"),
                source="osm_overpass",
                lat=round(float(centroid.y), 6),
                lon=round(float(centroid.x), 6),
                reported_acres=acres,
                geometry_geojson=shapely_to_geojson(geom),
                notes=str(tags.get("description") or "Mapped via OpenStreetMap Overpass API."),
            )
        )
    return sites, warnings


def discover_sites(
    config: AppConfig,
    repo_root: Path,
    cache: ResponseCache,
    client: httpx.Client | None = None,
) -> tuple[list[SiteRecord], list[str]]:
    """Combine custom sites and OSM-discovered data centers, deduplicating close overlaps."""
    all_sites: list[SiteRecord] = []
    warnings: list[str] = []

    if config.sources.custom_sites_file:
        custom_path = (repo_root / config.sources.custom_sites_file).resolve()
        all_sites.extend(load_custom_sites(custom_path))

    if config.sources.osm_overpass:
        osm_sites, osm_warnings = fetch_osm_datacenters(config.region.bbox, cache, client=client)
        warnings.extend(osm_warnings)
        for candidate in osm_sites:
            cand_geom = Point(candidate.lon, candidate.lat)
            duplicate = any(
                geometry_distance_km(cand_geom, Point(existing.lon, existing.lat)) < 0.25
                for existing in all_sites
            )
            if not duplicate:
                all_sites.append(candidate)

    return all_sites, warnings
