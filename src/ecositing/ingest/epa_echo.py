"""EPA ECHO REST API client for Clean Water / Clean Air regulated facilities."""

from __future__ import annotations

from typing import Any

import httpx

from ecositing.cache import ResponseCache
from ecositing.models import RegulatoryFacility

ECHO_COMBINED_URL = "https://echodata.epa.gov/echo/echo_rest_services.get_facilities"
ECHO_QID_URL = "https://echodata.epa.gov/echo/echo_rest_services.get_qid"
USER_AGENT = "EcoSiting/0.1.0 (open-source public-interest environmental atlas)"


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    return str(val).strip().upper() in {"Y", "YES", "1", "TRUE"}


def _to_int(val: Any) -> int:
    try:
        return int(float(val))
    except (TypeError, ValueError):
        return 0


def _to_float(val: Any) -> float | None:
    try:
        return round(float(val), 2)
    except (TypeError, ValueError):
        return None


def fetch_echo_facilities(
    lat: float,
    lon: float,
    radius_miles: float,
    cache: ResponseCache,
    client: httpx.Client | None = None,
) -> tuple[list[RegulatoryFacility], list[str]]:
    """Query EPA ECHO for regulated facilities within radius_miles of (lat, lon)."""
    radius = min(25.0, max(0.5, round(radius_miles, 2)))
    params = {
        "p_lat": round(lat, 5),
        "p_long": round(lon, 5),
        "p_radius": radius,
        "output": "JSON",
    }
    cached = cache.get("epa_echo", "facilities", params)
    warnings: list[str] = []

    raw_facilities: list[dict[str, Any]] | None = cached
    if raw_facilities is None:
        own_client = client is None
        http = client or httpx.Client(timeout=25.0, headers={"User-Agent": USER_AGENT})
        try:
            resp = http.get(ECHO_COMBINED_URL, params=params)
            resp.raise_for_status()
            payload = resp.json()
            results = payload.get("Results") or {}
            facilities_list = results.get("Facilities")

            if facilities_list is None:
                qid = results.get("QueryID")
                query_rows = _to_int(results.get("QueryRows"))
                if qid and query_rows > 0:
                    qid_resp = http.get(
                        ECHO_QID_URL,
                        params={
                            "qid": qid,
                            "output": "JSON",
                            "responseset": 50,
                        },
                    )
                    qid_resp.raise_for_status()
                    qid_payload = qid_resp.json()
                    facilities_list = (qid_payload.get("Results") or {}).get("Facilities") or []
                else:
                    facilities_list = []

            raw_facilities = facilities_list if isinstance(facilities_list, list) else []
            cache.set("epa_echo", "facilities", raw_facilities, params)
        except Exception as exc:
            warnings.append(f"EPA ECHO query warning: {exc}")
            raw_facilities = []
        finally:
            if own_client:
                http.close()

    parsed: list[RegulatoryFacility] = []
    for item in raw_facilities[:50]:
        name = item.get("FacName") or item.get("CWPName") or "Unnamed Regulated Facility"
        cwa = _to_bool(item.get("CWAFlag")) or _to_bool(item.get("CWPFlg")) or bool(item.get("CWPPermitStatusDesc"))
        caa = _to_bool(item.get("CAAFlag")) or _to_bool(item.get("AIRFlag")) or _to_bool(item.get("CAAPermitStatusDesc"))
        qtrs_nc = max(
            _to_int(item.get("FacQtrsWithNC")),
            _to_int(item.get("CWPQtrsWithNC")),
            _to_int(item.get("CAAQtrsWithNC")),
            _to_int(item.get("Qtrs12Status")),
        )
        comp_status = str(item.get("FacComplianceStatus") or "").strip().lower()
        status_has_violation = "violation" in comp_status and "no violation" not in comp_status
        in_nc = (
            qtrs_nc > 0
            or _to_bool(item.get("FacSNCFlg"))
            or _to_bool(item.get("CurrVioFlag"))
            or status_has_violation
        )
        parsed.append(
            RegulatoryFacility(
                registry_id=str(item.get("RegistryID") or item.get("SourceID") or ""),
                name=str(name),
                distance_miles=_to_float(item.get("Distance")),
                cwa_permit=cwa,
                caa_permit=caa,
                in_noncompliance=in_nc,
                qtrs_noncompliant=qtrs_nc,
            )
        )
    return parsed, warnings
