"""NC OneMap public parcel polygon lookup for exact county property boundaries."""

from __future__ import annotations

import httpx
from shapely.ops import unary_union

from ecositing.cache import ResponseCache
from ecositing.ecology.geo_utils import (
    geojson_to_shapely,
    geometry_area_acres,
    shapely_to_geojson,
)
from ecositing.ingest.sites import slugify
from ecositing.models import SiteRecord

NC_ONEMAP_PARCELS_URL = (
    "https://services.nconemap.gov/secure/rest/services/NC1Map_Parcels/FeatureServer/1/query"
)
USER_AGENT = "EcoSiting/0.1.0 (open-source public-interest environmental atlas)"


def normalize_nc_county(county: str) -> str:
    """Normalize 'Brunswick County, North Carolina' -> 'Brunswick' for NC OneMap queries."""
    cleaned = county.strip()
    if "," in cleaned:
        cleaned = cleaned.split(",", 1)[0].strip()
    if cleaned.lower().endswith(" county"):
        cleaned = cleaned[:-7].strip()
    return cleaned


def fetch_nc_parcel_site(
    county: str,
    parcel_ids: list[str],
    name: str,
    site_type: str = "proposed_datacenter",
    cache: ResponseCache | None = None,
    client: httpx.Client | None = None,
) -> SiteRecord:
    """Fetch official North Carolina county tax parcel polygon(s) from NC OneMap."""
    cleaned_ids = [p.strip() for p in parcel_ids if p.strip()]
    if not cleaned_ids:
        raise ValueError("At least one parcel ID must be provided.")

    norm_county = normalize_nc_county(county)
    safe_county = norm_county.replace("'", "''")
    id_clauses = " OR ".join(f"parno='{p.replace(chr(39), chr(39) * 2)}'" for p in cleaned_ids)
    where = f"cntyname='{safe_county}' AND ({id_clauses})"
    cache_params = {"county": safe_county.lower(), "parcels": sorted(cleaned_ids)}

    fc = cache.get("nc_onemap", "parcels", cache_params) if cache else None
    if fc is None:
        own_client = client is None
        http = client or httpx.Client(timeout=30.0, headers={"User-Agent": USER_AGENT})
        try:
            resp = http.get(
                NC_ONEMAP_PARCELS_URL,
                params={
                    "where": where,
                    "outFields": "parno,ownname,gisacres,siteadd,cntyname",
                    "outSR": "4326",
                    "f": "geojson",
                },
            )
            resp.raise_for_status()
            fc = resp.json()
            if cache and fc.get("features"):
                cache.set("nc_onemap", "parcels", fc, cache_params)
        finally:
            if own_client:
                http.close()

    features = fc.get("features") or []
    if not features:
        raise LookupError(f"No NC OneMap parcels found in {county} County for IDs: {', '.join(cleaned_ids)}")

    geoms = [geojson_to_shapely(f["geometry"]) for f in features if f.get("geometry")]
    merged = unary_union(geoms).simplify(0.00015, preserve_topology=True)
    centroid = merged.centroid

    gis_acres = sum(float((f.get("properties") or {}).get("gisacres") or 0.0) for f in features)
    acres = round(gis_acres, 2) if gis_acres > 0 else round(geometry_area_acres(merged), 2)
    owners = sorted(
        {
            str((f.get("properties") or {}).get("ownname") or "").strip()
            for f in features
            if (f.get("properties") or {}).get("ownname")
        }
    )

    return SiteRecord(
        site_id=slugify(name),
        name=name,
        site_type=site_type,
        status="proposed",
        operator=", ".join(owners) if owners else "Unknown",
        source="nc_onemap_parcels",
        lat=round(float(centroid.y), 6),
        lon=round(float(centroid.x), 6),
        reported_acres=acres,
        geometry_geojson=shapely_to_geojson(merged),
        notes=f"Official NC OneMap tax parcel(s): {', '.join(cleaned_ids)} ({county} County, NC).",
    )
