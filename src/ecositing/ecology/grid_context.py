"""EPA eGRID regional electricity carbon intensity and generation mix lookup."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class EgridSubregionInfo:
    code: str
    name: str
    co2_lb_per_mwh: float
    clean_pct: float  # Nuclear + Hydro + Wind + Solar + Geothermal
    fossil_pct: float  # Coal + Natural Gas + Oil


# Authoritative EPA eGRID 2022/2023 summary subregion factors (lb CO2/MWh)
EGRID_SUBREGIONS: dict[str, EgridSubregionInfo] = {
    "SRVC": EgridSubregionInfo("SRVC", "SERC Virginia/Carolina", 632.0, 42.5, 57.5),
    "SRSO": EgridSubregionInfo("SRSO", "SERC South", 892.0, 26.0, 74.0),
    "SRTV": EgridSubregionInfo("SRTV", "SERC Tennessee Valley", 834.0, 40.5, 59.5),
    "SRMW": EgridSubregionInfo("SRMW", "SERC Midwest", 1368.0, 22.0, 78.0),
    "SRMV": EgridSubregionInfo("SRMV", "SERC Mississippi Valley", 755.0, 24.0, 76.0),
    "FRCC": EgridSubregionInfo("FRCC", "FRCC All (Florida)", 816.0, 20.5, 79.5),
    "RFCW": EgridSubregionInfo("RFCW", "RFC West", 974.0, 32.0, 68.0),
    "RFCE": EgridSubregionInfo("RFCE", "RFC East", 654.0, 46.0, 54.0),
    "RFCM": EgridSubregionInfo("RFCM", "RFC Michigan", 1030.0, 28.0, 72.0),
    "ERCT": EgridSubregionInfo("ERCT", "ERCOT All (Texas)", 771.0, 38.0, 62.0),
    "WECC": EgridSubregionInfo("WECC", "WECC Regional Average", 620.0, 52.0, 48.0),
    "CAMX": EgridSubregionInfo("CAMX", "WECC California", 497.0, 56.0, 44.0),
    "NWPP": EgridSubregionInfo("NWPP", "WECC Northwest", 603.0, 60.0, 40.0),
    "AZNM": EgridSubregionInfo("AZNM", "WECC Southwest", 776.0, 36.0, 64.0),
    "RMPA": EgridSubregionInfo("RMPA", "WECC Rockies", 1126.0, 35.0, 65.0),
    "NEWE": EgridSubregionInfo("NEWE", "NPCC New England", 535.0, 49.0, 51.0),
    "NYUP": EgridSubregionInfo("NYUP", "NPCC Upstate NY", 274.0, 78.0, 22.0),
    "NYCW": EgridSubregionInfo("NYCW", "NPCC NYC/Westchester", 856.0, 12.0, 88.0),
    "MROE": EgridSubregionInfo("MROE", "MRO East", 1479.0, 21.0, 79.0),
    "MROW": EgridSubregionInfo("MROW", "MRO West", 939.0, 47.0, 53.0),
    "SPSO": EgridSubregionInfo("SPSO", "SPP South", 957.0, 41.0, 59.0),
    "SPNO": EgridSubregionInfo("SPNO", "SPP North", 955.0, 48.0, 52.0),
    "USAVG": EgridSubregionInfo("USAVG", "U.S. National Average", 823.0, 40.0, 60.0),
}


def get_egrid_context(subregion_code: str) -> EgridSubregionInfo:
    """Return EPA eGRID context for a subregion code, falling back to U.S. average."""
    code = (subregion_code or "USAVG").strip().upper()
    return EGRID_SUBREGIONS.get(code, EGRID_SUBREGIONS["USAVG"])
