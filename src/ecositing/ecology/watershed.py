"""Watershed (USGS NLDI + WBD HUC-12) and Wetlands (USFWS NWI) enrichment."""

from __future__ import annotations

from typing import Any

import httpx
from shapely.geometry import Polygon
from shapely.ops import unary_union

from ecositing.cache import ResponseCache
from ecositing.ecology.geo_utils import (
    arcgis_feature_to_shapely,
    geometry_area_acres,
    geometry_length_km,
    shapely_to_geojson,
)
from ecositing.models import WatershedMetrics

NLDI_POSITION_URL = "https://api.water.usgs.gov/nldi/linked-data/comid/position"
NLDI_FLOWLINES_TMPL = "https://api.water.usgs.gov/nldi/linked-data/comid/{comid}/navigation/DM/flowlines"
USGS_WBD_HUC12_URL = "https://hydro.nationalmap.gov/arcgis/rest/services/wbd/MapServer/6/query"
NWI_URLS = [
    "https://fwspublicservices.wim.usgs.gov/wetlandsmapservice/rest/services/Wetlands/MapServer/0/query",
    "https://services.arcgis.com/P3ePLMYs2RVChkJx/arcgis/rest/services/USA_Wetlands/FeatureServer/0/query",
]

# Authoritative HUC-8 names for key coastal/regional basins (fallback if not returned by WBD)
KNOWN_HUC8_NAMES = {
    "03030005": "Lower Cape Fear",
    "03040206": "Waccamaw",
    "03040208": "Shallotte-Lockwood Folly Coastal",
    "03030007": "Northeast Cape Fear",
    "03030004": "Upper Cape Fear",
    "03040207": "Carolina Coastal-Sampit",
}

USER_AGENT = "EcoSiting/0.1.0 (open-source public-interest environmental atlas)"


def _query_huc12(
    lat: float,
    lon: float,
    cache: ResponseCache,
    http: httpx.Client,
) -> tuple[str | None, str | None, str | None, str | None, list[str]]:
    params = {
        "geometry": f"{lon},{lat}",
        "geometryType": "esriGeometryPoint",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "huc12,name,states",
        "returnGeometry": "false",
        "f": "json",
    }
    cached = cache.get("usgs_wbd", "huc12", {"lat": round(lat, 5), "lon": round(lon, 5)})
    warnings: list[str] = []
    data = cached
    if data is None:
        try:
            resp = http.get(USGS_WBD_HUC12_URL, params=params)
            resp.raise_for_status()
            data = resp.json()
            cache.set("usgs_wbd", "huc12", data, {"lat": round(lat, 5), "lon": round(lon, 5)})
        except Exception as exc:
            warnings.append(f"USGS WBD HUC-12 query warning: {exc}")
            return None, None, None, None, warnings

    features = data.get("features") or []
    if not features:
        return None, None, None, None, warnings

    attrs = features[0].get("attributes") or {}
    huc12 = attrs.get("huc12") or attrs.get("HUC12")
    huc12_name = attrs.get("name") or attrs.get("NAME")
    huc8 = str(huc12)[:8] if huc12 else None
    basin_name = KNOWN_HUC8_NAMES.get(huc8 or "", f"HUC-8 {huc8}" if huc8 else None)
    return (
        str(huc12) if huc12 else None,
        str(huc12_name) if huc12_name else None,
        huc8,
        basin_name,
        warnings,
    )


def _query_nldi_downstream(
    lat: float,
    lon: float,
    distance_km: float,
    cache: ResponseCache,
    http: httpx.Client,
) -> tuple[str | None, float, dict[str, Any] | None, list[str]]:
    key_params = {"lat": round(lat, 5), "lon": round(lon, 5), "dist": round(distance_km, 1)}
    cached = cache.get("usgs_nldi", "downstream", key_params)
    warnings: list[str] = []
    if cached is not None:
        return (
            cached.get("comid"),
            float(cached.get("length_km") or 0.0),
            cached.get("geojson"),
            warnings,
        )

    comid: str | None = None
    try:
        pos_resp = http.get(
            NLDI_POSITION_URL,
            params={"coords": f"POINT({lon:.6f} {lat:.6f})", "f": "json"},
        )
        pos_resp.raise_for_status()
        pos_data = pos_resp.json()
        features = pos_data.get("features") or []
        if features:
            props = features[0].get("properties") or {}
            comid = str(props.get("identifier") or props.get("comid") or "")
    except Exception as exc:
        warnings.append(f"USGS NLDI ComID lookup warning: {exc}")
        return None, 0.0, None, warnings

    if not comid:
        return None, 0.0, None, warnings

    flow_fc: dict[str, Any] | None = None
    total_length_km = 0.0
    try:
        flow_resp = http.get(
            NLDI_FLOWLINES_TMPL.format(comid=comid),
            params={"distance": round(distance_km, 1), "f": "json"},
        )
        flow_resp.raise_for_status()
        flow_fc = flow_resp.json()
        geoms = []
        for feat in flow_fc.get("features") or []:
            g = arcgis_feature_to_shapely(feat)
            if g is not None and not g.is_empty:
                geoms.append(g)
        if geoms:
            total_length_km = round(geometry_length_km(unary_union(geoms)), 2)
    except Exception as exc:
        warnings.append(f"USGS NLDI downstream trace warning: {exc}")

    cache.set(
        "usgs_nldi",
        "downstream",
        {"comid": comid, "length_km": total_length_km, "geojson": flow_fc},
        key_params,
    )
    return comid, total_length_km, flow_fc, warnings


def _query_nwi_wetlands(
    buffer_poly: Polygon,
    cache: ResponseCache,
    http: httpx.Client,
) -> tuple[int, float, dict[str, float], list[dict[str, Any]], list[str]]:
    minx, miny, maxx, maxy = buffer_poly.bounds
    key_params = {"bbox": [round(x, 4) for x in (minx, miny, maxx, maxy)]}
    cached = cache.get("usfws_nwi", "wetlands", key_params)
    warnings: list[str] = []

    raw_features: list[dict[str, Any]] | None = cached
    if raw_features is None:
        params = {
            "geometry": f"{minx},{miny},{maxx},{maxy}",
            "geometryType": "esriGeometryEnvelope",
            "inSR": "4326",
            "outSR": "4326",
            "spatialRel": "esriSpatialRelIntersects",
            "outFields": "WETLAND_TYPE,ATTRIBUTE,ACRES",
            "returnGeometry": "true",
            "resultRecordCount": 250,
            "f": "geojson",
        }
        for url in NWI_URLS:
            try:
                resp = http.get(url, params=params)
                resp.raise_for_status()
                payload = resp.json()
                if "error" in payload:
                    warnings.append(f"NWI endpoint {url} returned error: {payload['error']}")
                    continue
                raw_features = payload.get("features") or []
                cache.set("usfws_nwi", "wetlands", raw_features, key_params)
                break
            except Exception as exc:
                warnings.append(f"NWI endpoint {url} failed: {exc}")

    if not raw_features:
        return 0, 0.0, {}, [], warnings

    by_type: dict[str, float] = {}
    clipped_geoms: list[dict[str, Any]] = []
    count = 0
    total_acres = 0.0

    for feat in raw_features:
        props = feat.get("properties") or {}
        geom = arcgis_feature_to_shapely(feat)
        if geom is None or geom.is_empty:
            continue
        inter = geom.intersection(buffer_poly)
        if inter.is_empty:
            continue
        acres = geometry_area_acres(inter)
        if acres <= 0.01:
            continue
        wtype = str(props.get("WETLAND_TYPE") or props.get("ATTRIBUTE") or "Wetland")
        by_type[wtype] = round(by_type.get(wtype, 0.0) + acres, 2)
        total_acres += acres
        count += 1
        if len(clipped_geoms) < 80:
            simplified = inter.simplify(0.0002, preserve_topology=True)
            if not simplified.is_empty:
                clipped_geoms.append(
                    {
                        "type": "Feature",
                        "properties": {
                            "wetland_type": wtype,
                            "attribute": str(props.get("ATTRIBUTE") or ""),
                            "acres": round(acres, 2),
                        },
                        "geometry": shapely_to_geojson(simplified),
                    }
                )

    return count, round(total_acres, 2), by_type, clipped_geoms, warnings


def enrich_watershed(
    lat: float,
    lon: float,
    buffer_poly: Polygon,
    downstream_trace_km: float,
    cache: ResponseCache,
    client: httpx.Client | None = None,
) -> WatershedMetrics:
    """Run USGS WBD HUC-12, USGS NLDI downstream trace, and USFWS NWI wetland queries."""
    own_client = client is None
    http = client or httpx.Client(timeout=30.0, headers={"User-Agent": USER_AGENT})
    warnings: list[str] = []
    try:
        huc12, huc12_name, huc8, basin_name, w1 = _query_huc12(lat, lon, cache, http)
        warnings.extend(w1)

        comid, down_km, flow_geojson, w2 = _query_nldi_downstream(
            lat, lon, downstream_trace_km, cache, http
        )
        warnings.extend(w2)

        w_count, w_acres, w_by_type, w_geoms, w3 = _query_nwi_wetlands(buffer_poly, cache, http)
        warnings.extend(w3)
    finally:
        if own_client:
            http.close()

    return WatershedMetrics(
        huc12=huc12,
        huc12_name=huc12_name,
        huc8=huc8,
        basin_name=basin_name,
        comid=comid,
        downstream_length_km=down_km,
        downstream_flowline_geojson=flow_geojson,
        wetland_count=w_count,
        wetland_acres_in_buffer=w_acres,
        wetland_by_type=w_by_type,
        wetland_geometries_geojson=w_geoms,
        api_warnings=warnings,
    )
