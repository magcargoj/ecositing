"""Offline HTTP-mocked unit tests for public ecological & regulatory API clients."""

from __future__ import annotations

import httpx
import respx
from shapely.geometry import Point

from ecositing.cache import ResponseCache
from ecositing.ecology.biodiversity import (
    CRITHAB_URLS,
    GBIF_OCC_URL,
    INAT_OBS_URL,
    enrich_biodiversity,
)
from ecositing.ecology.geo_utils import make_metric_buffer
from ecositing.ecology.protected_areas import PADUS_URLS, enrich_protected_areas
from ecositing.ecology.watershed import (
    NLDI_POSITION_URL,
    NWI_URLS,
    USGS_WBD_HUC12_URL,
    enrich_watershed,
)
from ecositing.ingest.epa_echo import ECHO_COMBINED_URL, fetch_echo_facilities
from ecositing.ingest.nc_parcels import NC_ONEMAP_PARCELS_URL, fetch_nc_parcel_site
from ecositing.ingest.sites import OVERPASS_URLS, fetch_osm_datacenters
from ecositing.models import PrioritySpeciesConfig


@respx.mock
def test_osm_overpass_discovery(tmp_path) -> None:
    respx.post(OVERPASS_URLS[0]).mock(
        return_value=httpx.Response(
            200,
            json={
                "elements": [
                    {
                        "type": "node",
                        "id": 9991,
                        "lat": 34.26,
                        "lon": -78.05,
                        "tags": {
                            "telecom": "data_center",
                            "name": "Cape Fear Edge Center",
                            "operator": "ExampleNet",
                        },
                    }
                ]
            },
        )
    )
    cache = ResponseCache(tmp_path / "cache.sqlite")
    sites, warnings = fetch_osm_datacenters([-78.66, 33.84, -77.93, 34.43], cache)
    assert not warnings
    assert len(sites) == 1
    assert sites[0].name == "Cape Fear Edge Center"
    assert sites[0].site_id == "osm-node-9991"


@respx.mock
def test_epa_echo_facilities(tmp_path) -> None:
    respx.get(ECHO_COMBINED_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "Results": {
                    "Facilities": [
                        {
                            "RegistryID": "1100001",
                            "FacName": "Brunswick Industrial Plant",
                            "Distance": "1.4",
                            "CWAFlag": "Y",
                            "CAAFlag": "Y",
                            "FacQtrsWithNC": "2",
                        },
                        {
                            "RegistryID": "1100002",
                            "FacName": "Compliant Facility",
                            "Distance": "2.1",
                            "FacComplianceStatus": "No Violation Identified",
                            "FacQtrsWithNC": "0",
                        },
                    ]
                }
            },
        )
    )
    cache = ResponseCache(tmp_path / "cache.sqlite")
    facilities, warnings = fetch_echo_facilities(34.3037, -78.3371, 3.0, cache)
    assert not warnings
    assert len(facilities) == 2
    assert facilities[0].cwa_permit is True
    assert facilities[0].caa_permit is True
    assert facilities[0].in_noncompliance is True
    assert facilities[1].in_noncompliance is False


@respx.mock
def test_watershed_and_wetlands(tmp_path) -> None:
    respx.get(USGS_WBD_HUC12_URL).mock(
        return_value=httpx.Response(
            200,
            json={"features": [{"attributes": {"huc12": "030300050401", "name": "Hood Creek"}}]},
        )
    )
    respx.get(NLDI_POSITION_URL).mock(
        return_value=httpx.Response(
            200,
            json={"features": [{"properties": {"identifier": "8832111"}}]},
        )
    )
    respx.get("https://api.water.usgs.gov/nldi/linked-data/comid/8832111/navigation/DM/flowlines").mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {},
                        "geometry": {
                            "type": "LineString",
                            "coordinates": [[-78.3371, 34.3037], [-78.2800, 34.3100]],
                        },
                    }
                ],
            },
        )
    )
    respx.get(NWI_URLS[0]).mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {
                            "WETLAND_TYPE": "Freshwater Forested/Shrub Wetland",
                            "ATTRIBUTE": "PFO1C",
                        },
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [-78.34, 34.30],
                                    [-78.33, 34.30],
                                    [-78.33, 34.31],
                                    [-78.34, 34.31],
                                    [-78.34, 34.30],
                                ]
                            ],
                        },
                    }
                ],
            },
        )
    )

    cache = ResponseCache(tmp_path / "cache.sqlite")
    buf = make_metric_buffer(Point(-78.3371, 34.3037), 3.0)
    metrics = enrich_watershed(34.3037, -78.3371, buf, 15.0, cache)
    assert metrics.huc12 == "030300050401"
    assert metrics.basin_name == "Lower Cape Fear"
    assert metrics.downstream_length_km > 4.0
    assert metrics.wetland_count == 1
    assert metrics.wetland_acres_in_buffer > 100.0


@respx.mock
def test_biodiversity_priority_species_and_padus(tmp_path) -> None:
    respx.get(CRITHAB_URLS[0]).mock(return_value=httpx.Response(200, json={"features": []}))

    def _gbif_handler(request: httpx.Request) -> httpx.Response:
        if request.url.params.get("scientificName") == "Dionaea muscipula":
            return httpx.Response(
                200,
                json={
                    "count": 7,
                    "results": [
                        {
                            "species": "Dionaea muscipula",
                            "decimalLatitude": 34.046,
                            "decimalLongitude": -78.277,
                        }
                    ],
                },
            )
        return httpx.Response(
            200,
            json={
                "count": 120,
                "facets": [{"field": "SPECIES_KEY", "counts": [{"name": str(i)} for i in range(45)]}],
                "results": [
                    {
                        "species": "Dionaea muscipula",
                        "vernacularName": "Venus Flytrap",
                        "iucnRedListCategory": "VU",
                        "class": "Magnoliopsida",
                        "decimalLatitude": 34.046,
                        "decimalLongitude": -78.277,
                    }
                ],
            },
        )

    respx.get(GBIF_OCC_URL).mock(side_effect=_gbif_handler)
    respx.get(INAT_OBS_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "results": [
                    {
                        "location": "34.046,-78.277",
                        "taxon": {
                            "name": "Dionaea muscipula",
                            "preferred_common_name": "Venus Flytrap",
                            "threatened": True,
                        },
                    },
                    # Outside polygon — should be clipped out!
                    {
                        "location": "35.500,-79.500",
                        "taxon": {"name": "Far Away Bird", "threatened": False},
                    },
                ]
            },
        )
    )
    respx.get(PADUS_URLS[0]).mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {
                            "Unit_Nm": "Green Swamp Preserve",
                            "d_Mang_Name": "The Nature Conservancy",
                            "GIS_Acres": 17000,
                        },
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [-78.30, 34.04],
                                    [-78.285, 34.04],
                                    [-78.285, 34.06],
                                    [-78.30, 34.06],
                                    [-78.30, 34.04],
                                ]
                            ],
                        },
                    }
                ],
            },
        )
    )

    cache = ResponseCache(tmp_path / "cache.sqlite")
    pt = Point(-78.278, 34.045)
    buf = make_metric_buffer(pt, 3.0)
    priority = [
        PrioritySpeciesConfig(
            scientific_name="Dionaea muscipula",
            common_name="Venus Flytrap",
            status="IUCN Vulnerable",
            habitat="Wet longleaf savannas",
        )
    ]
    bio = enrich_biodiversity(buf, priority, cache)
    assert bio.gbif_unique_species == 45
    assert bio.inat_total_observations == 1  # out-of-polygon record clipped
    assert len(bio.priority_species_matches) == 1
    assert bio.priority_species_matches[0].common_name == "Venus Flytrap"
    assert bio.priority_species_matches[0].observation_count == 8

    pad = enrich_protected_areas(pt, make_metric_buffer(pt, 5.0), cache)
    assert pad.nearest_name == "Green Swamp Preserve"
    assert pad.nearest_distance_km is not None and pad.nearest_distance_km < 1.5


@respx.mock
def test_nc_onemap_parcel_lookup(tmp_path) -> None:
    respx.get(NC_ONEMAP_PARCELS_URL).mock(
        return_value=httpx.Response(
            200,
            json={
                "type": "FeatureCollection",
                "features": [
                    {
                        "type": "Feature",
                        "properties": {
                            "parno": "22700001",
                            "ownname": "REALSTAR ACQUISITIONS LLC",
                            "gisacres": 556.65,
                            "cntyname": "Brunswick",
                        },
                        "geometry": {
                            "type": "Polygon",
                            "coordinates": [
                                [
                                    [-78.52, 33.92],
                                    [-78.50, 33.92],
                                    [-78.50, 33.94],
                                    [-78.52, 33.94],
                                    [-78.52, 33.92],
                                ]
                            ],
                        },
                    }
                ],
            },
        )
    )
    cache = ResponseCache(tmp_path / "cache.sqlite")
    site = fetch_nc_parcel_site(
        county="Brunswick County, North Carolina",
        parcel_ids=["22700001"],
        name="PD-184 Test",
        cache=cache,
    )
    assert site.reported_acres == 556.65
    assert site.operator == "REALSTAR ACQUISITIONS LLC"
    assert site.geometry_geojson["type"] == "Polygon"
