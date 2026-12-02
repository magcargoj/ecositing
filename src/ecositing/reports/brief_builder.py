"""Generates citation-backed Markdown Ecological Site Briefs for public hearings and land trusts."""

from __future__ import annotations

from pathlib import Path

from jinja2 import Template

from ecositing.models import AppConfig, CarbonFootprint, SiteAudit

BRIEF_TEMPLATE = Template(
    """# Ecological & Infrastructure Impact Dossier: {{ audit.site.name }}

> **Region:** {{ config.region.name }} | **Ecological Sensitivity Score:** **{{ "%.1f"|format(audit.score.total_score) }} / 100 ({{ audit.score.risk_tier }})**  
> **Site Type:** `{{ audit.site.site_type }}` | **Status:** `{{ audit.site.status }}` | **Coordinates:** `{{ audit.site.lat }}, {{ audit.site.lon }}`  
> **Analysis Buffer:** {{ audit.buffer_km }} km radius | **Audited:** {{ audit.audited_at[:19] }} UTC

---

## 1. Executive Summary

{% if audit.site.notes -%}
**Site Context:** {{ audit.site.notes }}
{% endif %}
- **Operator / Sponsor:** {{ audit.site.operator }}
- **Reported / Mapped Footprint:** {{ "%.1f acres"|format(audit.site.reported_acres) if audit.site.reported_acres else "Not yet disclosed" }}
- **Watershed (USGS HUC-12):** {{ audit.watershed.huc12_name or "Unknown" }} (`{{ audit.watershed.huc12 or "N/A" }}`) — Basin: **{{ audit.watershed.basin_name or "N/A" }}**
- **Mapped Wetlands in {{ audit.buffer_km }} km Buffer (USFWS NWI):** **{{ "%.1f"|format(audit.watershed.wetland_acres_in_buffer) }} acres** across {{ audit.watershed.wetland_count }} polygons
- **Documented Biodiversity (GBIF / iNaturalist):** {{ audit.biodiversity.gbif_unique_species }} GBIF species ({{ audit.biodiversity.gbif_total_occurrences }} occurrences), {{ audit.biodiversity.inat_unique_species }} iNaturalist species ({{ audit.biodiversity.inat_total_observations }} observations)
- **Nearest Protected Land (USGS PAD-US):** {% if audit.protected_areas.nearest_name %}{{ audit.protected_areas.nearest_name }} (**{{ "%.2f"|format(audit.protected_areas.nearest_distance_km) }} km**){% else %}None mapped within {{ config.region.proximity_buffer_km }} km{% endif %}

### Key Findings
{% for item in audit.score.key_findings -%}
- {{ item }}
{% endfor %}

---

## 2. Transparent 4-Pillar Ecological Sensitivity Breakdown

| Ecological Pillar | Score | Max | Key Evidence |
| :--- | :---: | :---: | :--- |
{% for p in audit.score.pillars -%}
| **{{ p.label }}** | **{{ "%.1f"|format(p.score) }}** | {{ "%.0f"|format(p.max_score) }} | {{ p.rationale | join(" ") }} |
{% endfor -%}
| **Total Composite Score** | **{{ "%.1f"|format(audit.score.total_score) }}** | **100** | **Risk Tier: {{ audit.score.risk_tier }}** |

---

## 3. Biodiversity & Priority / Endemic Species

{% if audit.biodiversity.critical_habitat_species -%}
> **USFWS Federally Designated Critical Habitat Overlap:** {{ audit.biodiversity.critical_habitat_species | join(", ") }} ({{ "%.1f"|format(audit.biodiversity.critical_habitat_overlap_acres) }} acres inside buffer).
{% endif %}

{% if audit.biodiversity.priority_species_matches -%}
### Confirmed Regional Priority & Endemic Species Inside {{ audit.buffer_km }} km Buffer

| Common Name | Scientific Name | Conservation Status | Documented Records | Habitat |
| :--- | :--- | :--- | :---: | :--- |
{% for sp in audit.biodiversity.priority_species_matches -%}
| **{{ sp.common_name }}** | *{{ sp.scientific_name }}* | {{ sp.status }} | {{ sp.observation_count }} ({{ sp.sources | join(", ") }}) | {{ sp.habitat }} |
{% endfor %}
{% else -%}
No regional Priority Watchlist species were returned in existing public GBIF/iNaturalist records inside this {{ audit.buffer_km }} km buffer. **Important:** absence in citizen-science records does not imply ecological absence on private parcels—a seasonal field biological survey is strongly recommended prior to clearing.
{% endif %}

---

## 4. Hydrology, Downstream Flow & Wetlands (USFWS NWI / USGS NLDI)

- **USGS NHDPlus ComID:** `{{ audit.watershed.comid or "N/A" }}`
- **Downstream Traced Flowlines:** {{ "%.1f"|format(audit.watershed.downstream_length_km) }} km traced downstream

{% if audit.watershed.wetland_by_type -%}
| USFWS NWI Wetland Class | Acres Inside Buffer |
| :--- | :---: |
{% for wtype, acres in audit.watershed.wetland_by_type.items() -%}
| {{ wtype }} | {{ "%.2f"|format(acres) }} |
{% endfor %}
{% endif %}

---

## 5. Nearby Protected Lands (USGS PAD-US within {{ config.region.proximity_buffer_km }} km)

{% if audit.protected_areas.areas_within_proximity -%}
| Protected Area | Manager / Owner | Designation | Distance (km) | Acres |
| :--- | :--- | :--- | :---: | :---: |
{% for area in audit.protected_areas.areas_within_proximity -%}
| **{{ area.name }}** | {{ area.manager }} | {{ area.designation or "—" }} | {{ "%.2f"|format(area.distance_km) }} | {{ "%.0f"|format(area.acres) }} |
{% endfor %}
{% else -%}
No USGS PAD-US protected lands were mapped within {{ config.region.proximity_buffer_km }} km.
{% endif %}

---

## 6. Regulatory Permits (EPA ECHO) & Regional Grid Carbon (EPA eGRID)

- **EPA eGRID Subregion:** `{{ audit.regulatory.egrid_subregion }}` ({{ audit.regulatory.egrid_subregion_name }})
  - **Grid Carbon Intensity:** {{ "%.0f"|format(audit.regulatory.egrid_co2_lb_per_mwh) }} lb $\\text{CO}_2$/MWh ({{ "%.1f"|format(audit.regulatory.egrid_fossil_pct) }}% fossil / {{ "%.1f"|format(audit.regulatory.egrid_clean_pct) }}% clean nuclear + renewables)
- **EPA ECHO Regulated Facilities within {{ config.region.proximity_buffer_km }} km:** {{ audit.regulatory.echo_facility_count }} total ({{ audit.regulatory.cwa_facility_count }} Clean Water Act, {{ audit.regulatory.caa_facility_count }} Clean Air Act, {{ audit.regulatory.noncompliant_count }} with recent non-compliance quarters)

{% if audit.regulatory.facilities -%}
| Facility Name | Distance (mi) | Clean Water | Clean Air | Recent Non-Compliance |
| :--- | :---: | :---: | :---: | :---: |
{% for f in audit.regulatory.facilities[:10] -%}
| {{ f.name }} | {{ f.distance_miles if f.distance_miles is not none else "—" }} | {{ "Yes" if f.cwa_permit else "No" }} | {{ "Yes" if f.caa_permit else "No" }} | {{ "Yes (" ~ f.qtrs_noncompliant ~ " qtrs)" if f.in_noncompliance else "No" }} |
{% endfor %}
{% endif %}

---

## 7. Key Questions for Public Hearings (Data Gaps)

{% for gap in audit.score.data_gaps -%}
1. {{ gap }}
{% endfor %}

## 8. Constructive Net-Positive Mitigation & Siting Recommendations

{% for lever in audit.score.mitigation_levers -%}
- {{ lever }}
{% endfor %}

---

### Compute Footprint & Open Data License
{% if footprint -%}
- **Self-Audited Run Footprint (CodeCarbon / Regional Grid):** `{{ "%.4f"|format(footprint.energy_wh) }} Wh` | `{{ "%.4f"|format(footprint.co2_grams) }} g CO2e` | `{{ "%.3f"|format(footprint.water_ml) }} mL H2O` ({{ footprint.tracker_mode }}, {{ footprint.duration_seconds }}s across full region run)
{% endif -%}
- **License:** CC-BY-4.0 — Free to copy, cite, and submit in public planning hearings with attribution to EcoSiting and underlying public agencies (USGS, USFWS, EPA, GBIF, iNaturalist, OpenStreetMap).
"""
)


def write_site_briefs(
    audits: list[SiteAudit],
    config: AppConfig,
    output_dir: Path,
    footprint: CarbonFootprint | None = None,
) -> list[Path]:
    """Render Markdown ecological dossiers for every audited site."""
    briefs_dir = output_dir / "briefs"
    briefs_dir.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []

    for audit in audits:
        md = BRIEF_TEMPLATE.render(audit=audit, config=config, footprint=footprint)
        path = briefs_dir / f"{audit.site.site_id}.md"
        path.write_text(md, encoding="utf-8")
        written.append(path)

    return written
