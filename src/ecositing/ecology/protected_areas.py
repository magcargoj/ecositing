"""USGS Protected Areas Database (PAD-US) proximity enrichment."""

from __future__ import annotations

from typing import Any

import httpx
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from ecositing.cache import ResponseCache
from ecositing.ecology.geo_utils import (
    arcgis_feature_to_shapely,
    geometry_area_acres,
    geometry_distance_km,
    shapely_to_geojson,
)
from ecositing.models import ProtectedAreaInfo, ProtectedAreaMetrics

PADUS_URLS = [
    "https://services.arcgis.com/v01gqwM5QqNysAAi/arcgis/rest/services/PADUS_Public_Access/FeatureServer/0/query",
    "https://services.arcgis.com/v01gqwM5QqNysAAi/arcgis/rest/services/PADUS_GAP_Status_Code/FeatureServer/0/query",
]

USER_AGENT = "EcoSiting/0.1.0 (open-source public-interest environmental atlas)"


def enrich_protected_areas(
    site_geom: BaseGeometry,
    proximity_poly: Polygon,
    cache: ResponseCache,
    client: httpx.Client | None = None,
) -> ProtectedAreaMetrics:
    """Find USGS PAD-US protected lands intersecting the proximity envelope around a site."""
    minx, miny, maxx, maxy = proximity_poly.bounds
    key_params = {"bbox": [round(x, 4) for x in (minx, miny, maxx, maxy)]}
    cached = cache.get("usgs_padus", "protected", key_params)
    warnings: list[str] = []

    raw_features: list[dict[str, Any]] | None = cached
    if raw_features is None:
        own_client = client is None
        http = client or httpx.Client(timeout=30.0, headers={"User-Agent": USER_AGENT})
        params = {
            "geometry": f"{minx},{miny},{maxx},{maxy}",
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "outSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "*",
            "returnGeometry": "true",
            "resultRecordCount": 60,
            "f": "geojson",
        }
        try:
            for url in PADUS_URLS:
                try:
                    resp = http.get(url, params=params)
                    resp.raise_for_status()
                    payload = resp.json()
                    if "error" in payload:
                        warnings.append(f"PAD-US endpoint {url} error: {payload['error']}")
                        continue
                    raw_features = payload.get("features") or []
                    cache.set("usgs_padus", "protected", raw_features, key_params)
                    break
                except Exception as exc:
                    warnings.append(f"PAD-US endpoint {url} failed: {exc}")
        finally:
            if own_client:
                http.close()

    if not raw_features:
        return ProtectedAreaMetrics(api_warnings=warnings)

    by_name: dict[str, ProtectedAreaInfo] = {}
    geoms: list[dict[str, Any]] = []

    for feat in raw_features:
        props = feat.get("properties") or {}
        geom = arcgis_feature_to_shapely(feat)
        if geom is None or geom.is_empty:
            continue
        if not geom.intersects(proximity_poly):
            continue

        dist_km = round(geometry_distance_km(site_geom, geom), 2)
        name = str(
            props.get("Unit_Nm")
            or props.get("Loc_Nm")
            or props.get("UNIT_NM")
            or props.get("d_Des_Tp")
            or "Protected Area"
        )
        manager = str(props.get("d_Mang_Name") or props.get("Mang_Name") or props.get("d_Own_Name") or "Public/Conservation")
        designation = str(props.get("d_Des_Tp") or props.get("Des_Tp") or "")
        gap_status = str(props.get("GAP_Sts") or props.get("d_GAP_Sts") or "")
        acres = props.get("GIS_Acres")
        acres_val = round(float(acres), 1) if acres is not None else round(geometry_area_acres(geom), 1)

        existing = by_name.get(name)
        if existing is None or dist_km < existing.distance_km:
            by_name[name] = ProtectedAreaInfo(
                name=name,
                manager=manager,
                designation=designation,
                gap_status=gap_status,
                distance_km=dist_km,
                acres=acres_val,
            )

        if len(geoms) < 35:
            clipped = geom.intersection(proximity_poly).simplify(0.0003, preserve_topology=True)
            if not clipped.is_empty:
                geoms.append(
                    {
                        "type": "Feature",
                        "properties": {
                            "name": name,
                            "manager": manager,
                            "designation": designation,
                            "distance_km": dist_km,
                        },
                        "geometry": shapely_to_geojson(clipped),
                    }
                )

    areas = sorted(by_name.values(), key=lambda a: a.distance_km)
    nearest = areas[0] if areas else None
    return ProtectedAreaMetrics(
        nearest_distance_km=nearest.distance_km if nearest else None,
        nearest_name=nearest.name if nearest else None,
        areas_within_proximity=areas[:15],
        protected_geometries_geojson=geoms,
        api_warnings=warnings,
    )
