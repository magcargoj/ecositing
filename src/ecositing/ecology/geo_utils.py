"""Lightweight geodesic and geometry helpers using Shapely + PyProj."""

from __future__ import annotations

import math
from typing import Any

import numpy as np
from pyproj import CRS, Transformer
from shapely import transform as shapely_transform_coords
from shapely.geometry import (
    LineString,
    MultiLineString,
    MultiPolygon,
    Point,
    Polygon,
    mapping,
    shape,
)
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import orient

SQ_METERS_PER_ACRE = 4046.8564224


def utm_epsg_for_lon_lat(lon: float, lat: float) -> int:
    """Return the exact WGS84 UTM EPSG code for any (lon, lat) coordinate."""
    zone = int(math.floor((lon + 180.0) / 6.0)) + 1
    zone = max(1, min(60, zone))
    return (32600 + zone) if lat >= 0 else (32700 + zone)


def _transformers_for_geom(geom: BaseGeometry) -> tuple[Transformer, Transformer]:
    centroid = geom.centroid
    epsg = utm_epsg_for_lon_lat(centroid.x, centroid.y)
    wgs84 = CRS.from_epsg(4326)
    utm = CRS.from_epsg(epsg)
    to_utm = Transformer.from_crs(wgs84, utm, always_xy=True)
    to_wgs = Transformer.from_crs(utm, wgs84, always_xy=True)
    return to_utm, to_wgs


def _reproject(geom: BaseGeometry, transformer: Transformer) -> BaseGeometry:
    def _fn(coords: np.ndarray) -> np.ndarray:
        x, y = transformer.transform(coords[:, 0], coords[:, 1])
        return np.column_stack([x, y])

    return shapely_transform_coords(geom, _fn)


def make_metric_buffer(geom_wgs84: BaseGeometry, radius_km: float, quad_segs: int = 16) -> Polygon:
    """Create a metric buffer around a WGS84 geometry and return a WGS84 Polygon."""
    to_utm, to_wgs = _transformers_for_geom(geom_wgs84)
    geom_utm = _reproject(geom_wgs84, to_utm)
    buffered_utm = geom_utm.buffer(radius_km * 1000.0, quad_segs=quad_segs)
    buffered_wgs = _reproject(buffered_utm, to_wgs)
    if isinstance(buffered_wgs, MultiPolygon):
        buffered_wgs = max(buffered_wgs.geoms, key=lambda g: g.area)
    return orient(buffered_wgs, sign=1.0)


def geometry_area_acres(geom_wgs84: BaseGeometry) -> float:
    """Calculate exact geodesic area of a WGS84 polygon/multipolygon in acres."""
    if geom_wgs84.is_empty:
        return 0.0
    to_utm, _ = _transformers_for_geom(geom_wgs84)
    geom_utm = _reproject(geom_wgs84, to_utm)
    return max(0.0, float(geom_utm.area) / SQ_METERS_PER_ACRE)


def geometry_length_km(geom_wgs84: BaseGeometry) -> float:
    """Calculate length of a WGS84 line geometry in kilometers."""
    if geom_wgs84.is_empty:
        return 0.0
    to_utm, _ = _transformers_for_geom(geom_wgs84)
    geom_utm = _reproject(geom_wgs84, to_utm)
    return max(0.0, float(geom_utm.length) / 1000.0)


def geometry_distance_km(geom_a: BaseGeometry, geom_b: BaseGeometry) -> float:
    """Calculate shortest distance between two WGS84 geometries in kilometers."""
    if geom_a.is_empty or geom_b.is_empty:
        return float("inf")
    to_utm, _ = _transformers_for_geom(geom_a)
    a_utm = _reproject(geom_a, to_utm)
    b_utm = _reproject(geom_b, to_utm)
    return max(0.0, float(a_utm.distance(b_utm)) / 1000.0)


def to_gbif_wkt(poly_wgs84: Polygon, simplify_tol: float = 0.002) -> str:
    """Serialize a Polygon to counter-clockwise WKT with compact coordinate precision for GBIF."""
    simplified = poly_wgs84.simplify(simplify_tol, preserve_topology=True)
    if not isinstance(simplified, Polygon) or simplified.is_empty:
        simplified = poly_wgs84.convex_hull
    ccw = orient(simplified, sign=1.0)
    coords = [(round(x, 5), round(y, 5)) for x, y in ccw.exterior.coords]
    if coords[0] != coords[-1]:
        coords.append(coords[0])
    coord_str = ", ".join(f"{x} {y}" for x, y in coords)
    return f"POLYGON(({coord_str}))"


def geojson_to_shapely(geojson_geom: dict[str, Any]) -> BaseGeometry:
    """Convert a GeoJSON geometry dict into a valid Shapely geometry."""
    geom = shape(geojson_geom)
    if not geom.is_valid:
        geom = geom.buffer(0)
    return geom


def shapely_to_geojson(geom: BaseGeometry) -> dict[str, Any]:
    """Convert a Shapely geometry into a plain GeoJSON geometry dict."""
    return json_safe_mapping(mapping(geom))


def json_safe_mapping(obj: Any) -> Any:
    """Convert tuples produced by shapely.geometry.mapping to plain JSON lists."""
    if isinstance(obj, tuple):
        return [json_safe_mapping(item) for item in obj]
    if isinstance(obj, list):
        return [json_safe_mapping(item) for item in obj]
    if isinstance(obj, dict):
        return {k: json_safe_mapping(v) for k, v in obj.items()}
    return obj


def arcgis_feature_to_shapely(feature: dict[str, Any]) -> BaseGeometry | None:
    """Convert either a GeoJSON feature or an Esri JSON feature into a Shapely geometry."""
    geom_raw = feature.get("geometry")
    if not geom_raw:
        return None
    if "type" in geom_raw and "coordinates" in geom_raw:
        try:
            return geojson_to_shapely(geom_raw)
        except Exception:
            return None
    if "rings" in geom_raw:
        rings = geom_raw["rings"]
        if not rings:
            return None
        try:
            poly = Polygon(rings[0], rings[1:] if len(rings) > 1 else None)
            return poly if poly.is_valid else poly.buffer(0)
        except Exception:
            return None
    if "paths" in geom_raw:
        paths = geom_raw["paths"]
        if not paths:
            return None
        lines = [LineString(p) for p in paths if len(p) >= 2]
        if not lines:
            return None
        return lines[0] if len(lines) == 1 else MultiLineString(lines)
    if "x" in geom_raw and "y" in geom_raw:
        return Point(geom_raw["x"], geom_raw["y"])
    return None
