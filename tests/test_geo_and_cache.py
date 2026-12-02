"""Unit tests for geodesic helpers and SQLite response caching."""

from __future__ import annotations

import math
import time

from shapely.geometry import Point, Polygon

from ecositing.cache import ResponseCache
from ecositing.ecology.geo_utils import (
    geometry_area_acres,
    geometry_distance_km,
    make_metric_buffer,
    to_gbif_wkt,
    utm_epsg_for_lon_lat,
)


def test_utm_zone_brunswick_nc() -> None:
    # Brunswick County, NC (~34.12 N, -78.26 W) is in UTM Zone 17N (EPSG:32617)
    assert utm_epsg_for_lon_lat(-78.26, 34.12) == 32617
    assert utm_epsg_for_lon_lat(-122.4, 37.7) == 32610


def test_metric_buffer_area_accuracy() -> None:
    pt = Point(-78.26, 34.12)
    buf = make_metric_buffer(pt, radius_km=3.0)
    assert isinstance(buf, Polygon)
    area_acres = geometry_area_acres(buf)
    # pi * 3000^2 m^2 / 4046.856 = ~6987 acres (polygon approximation slightly lower)
    expected_acres = (math.pi * 3000.0**2) / 4046.8564224
    assert expected_acres * 0.96 < area_acres < expected_acres * 1.02


def test_distance_and_gbif_wkt_ccw() -> None:
    p1 = Point(-78.3371, 34.3037)
    p2 = Point(-78.1881, 34.3011)
    dist = geometry_distance_km(p1, p2)
    assert 13.0 < dist < 14.5

    buf = make_metric_buffer(p1, radius_km=1.0)
    wkt = to_gbif_wkt(buf)
    assert wkt.startswith("POLYGON((") and wkt.endswith("))")
    assert buf.exterior.is_ccw


def test_response_cache_hit_and_ttl(tmp_path) -> None:
    cache = ResponseCache(tmp_path / "cache.sqlite", ttl_days=1)
    assert cache.get("ns", "item", {"a": 1}) is None

    cache.set("ns", "item", {"ok": True, "count": 42}, {"a": 1})
    assert cache.get("ns", "item", {"a": 1}) == {"ok": True, "count": 42}
    assert cache.get("ns", "item", {"a": 2}) is None

    # Force TTL expiration
    cache.ttl_seconds = 1
    time.sleep(1.1)
    assert cache.get("ns", "item", {"a": 1}) is None
