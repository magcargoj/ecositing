"""Generates citation-backed Written Public Comments and 2-Minute Spoken Hearing Scripts."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from jinja2 import Template
from pydantic import BaseModel

from ecositing.ai.permit_extractor import _call_ollama_json
from ecositing.models import (
    AIConfig,
    CarbonFootprint,
    PermitExtraction,
    PublicCommentBrief,
    SiteAudit,
)


class _BriefPayload(BaseModel):
    written_comment_markdown: str
    spoken_script_2min: str


BRIEF_SYSTEM_PROMPT = """You are an Environmental Science policy writer helping a local resident prepare constructive, respectful, scientifically rigorous public testimony for a county planning board, board of commissioners, or state environmental agency (NC DEQ).

STRICT RULES:
1. Use ONLY the verified facts provided in the JSON (extracted permit facts with `[Page N]` citations + federal/scientific GIS audit from USGS, USFWS, GBIF, iNaturalist, EPA). Never invent facts or statistics.
2. Adopt a calm, constructive, evidence-first tone—commissioners respond best to respectful residents citing exact acreage, watersheds, species records, and practical mitigation conditions rather than partisan rhetoric.
3. Tailor conditions strictly to the actual project type: for residential/commercial Planned Developments focus on wetland avoidance, stormwater/flooding, riparian buffers, land-trust corridor connectivity, and threatened species; only reference cooling towers or backup diesel generators if the filing is a data center or industrial facility.
4. Do NOT wrap output text in triple-backtick code fences.
5. Produce TWO plain-text/Markdown fields:
   - `written_comment_markdown`: A structured formal public comment letter (450–700 words) with clear sections: Purpose, Key Ecological & Permit Findings (with `[Page N]` and USGS/USFWS/GBIF/PAD-US citations), Unanswered Questions / Data Gaps, and Specific Recommended Conditions.
   - `spoken_script_2min`: A clear, natural, human-sounding spoken script timed strictly to ~2 minutes (240–290 words) ready to read aloud at a county hearing microphone (say "I am speaking" rather than "I am writing").
6. Return strictly valid JSON matching the schema."""


def _strip_code_fences(text: str) -> str:
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()
    return cleaned


HEARING_PACKET_TEMPLATE = Template(
    """# Public Hearing & Ecological Comment Packet: {{ extraction.project_name }}

> **Docket / Permit ID:** `{{ extraction.docket_or_permit_id or "Not specified" }}` | **Applicant:** {{ extraction.applicant or "Not specified" }}  
> **Source Filing:** `{{ extraction.source_file }}` ({{ extraction.pages_analyzed | length }} of {{ extraction.total_pages }} pages analyzed frugally via `{{ extraction.model_used }}`)  
> **Target Decision Body:** {{ brief.recipient_body }}  
> **Hearing / Comment Deadline:** {% if extraction.hearing_or_deadline.value %}{{ extraction.hearing_or_deadline.value }} *(Page {{ extraction.hearing_or_deadline.page }})*{% else %}Not stated in excerpts — verify on county/DEQ portal{% endif %}

---

## 1. Extracted Permit Facts (With Mandatory Page Citations)

| Field | Extracted Value | Page | Source Excerpt |
| :--- | :--- | :---: | :--- |
| **Tax Parcel ID(s)** | {{ extraction.parcel_ids | join(", ") if extraction.parcel_ids else "Not found" }} | — | Deterministic + AI match |
| **Total Acres** | {{ extraction.total_acres.value if extraction.total_acres.value is not none else "Not disclosed" }} | {{ extraction.total_acres.page or "—" }} | {{ extraction.total_acres.quote }} |
| **Mapped Wetlands** | {{ extraction.wetland_acres_total.value if extraction.wetland_acres_total.value is not none else "Not disclosed" }} | {{ extraction.wetland_acres_total.page or "—" }} | {{ extraction.wetland_acres_total.quote }} |
| **Proposed Wetland Fill** | {{ extraction.wetland_fill_acres.value if extraction.wetland_fill_acres.value is not none else "Not disclosed" }} | {{ extraction.wetland_fill_acres.page or "—" }} | {{ extraction.wetland_fill_acres.quote }} |
| **Power Load (MW)** | {{ extraction.proposed_load_mw.value if extraction.proposed_load_mw.value is not none else "Not disclosed" }} | {{ extraction.proposed_load_mw.page or "—" }} | {{ extraction.proposed_load_mw.quote }} |
| **Cooling System** | {{ extraction.cooling_system_type.value if extraction.cooling_system_type.value is not none else "Not disclosed" }} | {{ extraction.cooling_system_type.page or "—" }} | {{ extraction.cooling_system_type.quote }} |
| **Daily Water Use (MGD)** | {{ extraction.estimated_water_mgd.value if extraction.estimated_water_mgd.value is not none else "Not disclosed" }} | {{ extraction.estimated_water_mgd.page or "—" }} | {{ extraction.estimated_water_mgd.quote }} |
| **Backup Diesel Generators** | {{ extraction.backup_diesel_generators.value if extraction.backup_diesel_generators.value is not none else "Not disclosed" }} | {{ extraction.backup_diesel_generators.page or "—" }} | {{ extraction.backup_diesel_generators.quote }} |
| **Air Emissions (NOx / PM2.5)** | {{ extraction.air_emissions_summary.value if extraction.air_emissions_summary.value is not none else "Not disclosed" }} | {{ extraction.air_emissions_summary.page or "—" }} | {{ extraction.air_emissions_summary.quote }} |
| **Stormwater & Buffers** | {{ extraction.stormwater_and_buffer_notes.value if extraction.stormwater_and_buffer_notes.value is not none else "Not disclosed" }} | {{ extraction.stormwater_and_buffer_notes.page or "—" }} | {{ extraction.stormwater_and_buffer_notes.quote }} |

{% if extraction.ecological_red_flags -%}
### Ecological Red Flags Identified in Filing
{% for flag in extraction.ecological_red_flags -%}
- {{ flag }}
{% endfor %}
{% endif %}

{% if extraction.missing_disclosures -%}
### Missing Disclosures / Unanswered Questions
{% for gap in extraction.missing_disclosures -%}
- {{ gap }}
{% endfor %}
{% endif %}

---

{% if audit -%}
## 2. Independent Federal & Biodiversity Audit Summary (EcoSiting Phase 1)

- **Ecological Sensitivity Score:** **{{ "%.1f"|format(audit.score.total_score) }} / 100 ({{ audit.score.risk_tier }})**
- **Watershed (USGS HUC-12):** {{ audit.watershed.huc12_name or "Unknown" }} (`{{ audit.watershed.huc12 or "N/A" }}`) — Basin: **{{ audit.watershed.basin_name or "N/A" }}**
- **USFWS NWI Wetlands in {{ audit.buffer_km }} km Buffer:** **{{ "%.1f"|format(audit.watershed.wetland_acres_in_buffer) }} acres** across {{ audit.watershed.wetland_count }} polygons
- **Nearest Protected Land (USGS PAD-US):** {% if audit.protected_areas.nearest_name %}{{ audit.protected_areas.nearest_name }} (**{{ "%.2f"|format(audit.protected_areas.nearest_distance_km) }} km**){% else %}None within 5 km{% endif %}
- **Confirmed Priority / Endemic Species:** {% if audit.biodiversity.priority_species_matches %}{% for sp in audit.biodiversity.priority_species_matches %}{{ sp.common_name }} (*{{ sp.scientific_name }}*: {{ sp.observation_count }}){% if not loop.last %}, {% endif %}{% endfor %}{% else %}None yet logged in public GBIF/iNaturalist (field biological survey recommended){% endif %}

---
{% endif %}

## 3. Ready-to-Read 2-Minute Spoken Hearing Script
*(~{{ brief.word_count_spoken }} words · est. {{ brief.estimated_speaking_seconds }} seconds at normal speaking pace)*

{{ brief.spoken_script_2min }}

---

## 4. Formal Written Public Comment Letter (Ready to Email / Submit)

{{ brief.written_comment_markdown }}

---

### Compute Footprint & Public-Good Transparency
{% if footprint -%}
- **Self-Audited Local AI + GIS Footprint:** `{{ "%.4f"|format(footprint.energy_wh) }} Wh` | `{{ "%.4f"|format(footprint.co2_grams) }} g CO2e` | `{{ "%.3f"|format(footprint.water_ml) }} mL H2O` (100% local via `{{ extraction.model_used }}`, zero cloud data center usage · {{ footprint.duration_seconds }}s)
{% endif -%}
- **License:** CC-BY-4.0 — Free to edit, cite, and submit at public hearings. Always review every citation against the original filing before submitting official testimony.
"""
)


def _compact_audit_summary(audit: SiteAudit | None) -> dict | None:
    if audit is None:
        return None
    return {
        "ecological_score": audit.score.total_score,
        "risk_tier": audit.score.risk_tier,
        "huc12_name": audit.watershed.huc12_name,
        "huc12": audit.watershed.huc12,
        "basin_name": audit.watershed.basin_name,
        "wetland_acres_in_3km_buffer": audit.watershed.wetland_acres_in_buffer,
        "wetland_by_type": audit.watershed.wetland_by_type,
        "downstream_trace_km": audit.watershed.downstream_length_km,
        "nearest_protected_area": audit.protected_areas.nearest_name,
        "nearest_protected_km": audit.protected_areas.nearest_distance_km,
        "protected_areas_within_5km": [a.name for a in audit.protected_areas.areas_within_proximity[:6]],
        "gbif_unique_species": audit.biodiversity.gbif_unique_species,
        "inat_unique_species": audit.biodiversity.inat_unique_species,
        "priority_species_confirmed": [
            {
                "common_name": m.common_name,
                "scientific_name": m.scientific_name,
                "status": m.status,
                "records": m.observation_count,
            }
            for m in audit.biodiversity.priority_species_matches
        ],
        "egrid_subregion": audit.regulatory.egrid_subregion,
        "egrid_co2_lb_per_mwh": audit.regulatory.egrid_co2_lb_per_mwh,
        "recommended_mitigation_levers": audit.score.mitigation_levers,
    }


def generate_public_comment_brief(
    extraction: PermitExtraction,
    recipient_body: str,
    ai_config: AIConfig,
    audit: SiteAudit | None = None,
    client: httpx.Client | None = None,
) -> PublicCommentBrief:
    """Synthesize a cited written public comment + 2-minute spoken script via local Ollama."""
    context = {
        "recipient_body": recipient_body,
        "permit_extraction": extraction.model_dump(exclude={"extracted_at"}),
        "independent_ecological_audit": _compact_audit_summary(audit),
    }
    user_prompt = (
        "Draft the formal written public comment and 2-minute spoken script using ONLY the verified facts below:\n\n"
        + json.dumps(context, indent=2)
    )
    raw = _call_ollama_json(
        system_prompt=BRIEF_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        schema=_BriefPayload.model_json_schema(),
        ai_config=ai_config,
        client=client,
    )
    payload = _BriefPayload.model_validate(raw)
    written_clean = _strip_code_fences(payload.written_comment_markdown)
    spoken_clean = _strip_code_fences(payload.spoken_script_2min)
    words = len(spoken_clean.split())
    est_seconds = round((words / 135.0) * 60.0)

    return PublicCommentBrief(
        project_name=extraction.project_name,
        recipient_body=recipient_body,
        written_comment_markdown=written_clean,
        spoken_script_2min=spoken_clean,
        word_count_spoken=words,
        estimated_speaking_seconds=est_seconds,
        model_used=f"{ai_config.provider}/{ai_config.model}",
    )


def write_hearing_packet(
    extraction: PermitExtraction,
    brief: PublicCommentBrief,
    output_dir: Path,
    slug: str,
    audit: SiteAudit | None = None,
    footprint: CarbonFootprint | None = None,
) -> dict[str, Path]:
    """Write the Markdown public-hearing packet and raw extracted JSON."""
    permits_dir = output_dir / "permits"
    permits_dir.mkdir(parents=True, exist_ok=True)

    md_path = permits_dir / f"{slug}_hearing_packet.md"
    json_path = permits_dir / f"{slug}_extracted.json"

    md_text = HEARING_PACKET_TEMPLATE.render(
        extraction=extraction,
        brief=brief,
        audit=audit,
        footprint=footprint,
    )
    md_path.write_text(md_text, encoding="utf-8")
    json_path.write_text(
        json.dumps(
            {
                "extraction": extraction.model_dump(),
                "brief": brief.model_dump(),
                "footprint": footprint.model_dump() if footprint else None,
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    return {"hearing_packet_md": md_path, "extracted_json": json_path}
