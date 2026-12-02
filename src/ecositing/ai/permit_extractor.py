"""Local-first Ollama structured permit & zoning PDF extractor with mandatory page citations."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from ecositing.ai.pdf_reader import (
    extract_candidate_parcel_ids,
    filter_pages_by_case,
    format_pages_for_prompt,
    load_document_pages,
    select_high_signal_pages,
)
from ecositing.models import AIConfig, CitedFact, PermitExtraction


class _ExtractionPayload(BaseModel):
    """Structured JSON schema validated after local Ollama JSON output."""

    project_name: str = "Unnamed Proposal"
    docket_or_permit_id: str | None = None
    applicant: str | None = None
    county: str | None = None
    parcel_ids: list[str] = Field(default_factory=list)
    hearing_or_deadline: CitedFact = Field(default_factory=CitedFact)
    total_acres: CitedFact = Field(default_factory=CitedFact)
    wetland_acres_total: CitedFact = Field(default_factory=CitedFact)
    wetland_fill_acres: CitedFact = Field(default_factory=CitedFact)
    proposed_load_mw: CitedFact = Field(default_factory=CitedFact)
    cooling_system_type: CitedFact = Field(default_factory=CitedFact)
    estimated_water_mgd: CitedFact = Field(default_factory=CitedFact)
    backup_diesel_generators: CitedFact = Field(default_factory=CitedFact)
    air_emissions_summary: CitedFact = Field(default_factory=CitedFact)
    stormwater_and_buffer_notes: CitedFact = Field(default_factory=CitedFact)
    noise_and_lighting_notes: CitedFact = Field(default_factory=CitedFact)
    ecological_red_flags: list[str] = Field(default_factory=list)
    missing_disclosures: list[str] = Field(default_factory=list)


def _clean_fact(fact: CitedFact) -> CitedFact:
    quote = (fact.quote or "").strip()
    if quote.lower() in {"null", "none", "n/a"}:
        quote = ""
    val = fact.value
    if isinstance(val, str) and val.strip().lower() in {"null", "none", ""}:
        val = None
    return CitedFact(value=val, page=fact.page if val is not None else None, quote=quote if val is not None else "")


EXTRACTION_SYSTEM_PROMPT = """You are a rigorous Environmental Science permit auditor assisting local residents and conservation organizations.
Analyze ONLY the provided [Page N] excerpts from a county zoning filing, Planned Development packet, data center application, or state environmental permit notice.

STRICT ANTI-HALLUCINATION RULES:
1. Never invent, estimate, or guess any number, parcel ID, date, or technical specification.
2. For every non-null field, you MUST provide the exact integer `page` number from `[Page N]` and a short verbatim `quote` (<= 25 words) proving it.
3. If a relevant environmental spec is NOT disclosed in the excerpts, set its `value` to null and add a concise question to `missing_disclosures`. Only flag missing cooling-water or backup-diesel disclosures if the filing is a data center, power plant, or industrial facility (for residential/commercial developments, focus missing disclosures on wetland delineation/fill, stormwater/flooding, riparian buffers, and wildlife surveys).
4. Populate `ecological_red_flags` with specific concrete risks explicitly supported by the text (always include `[Page N]` in each bullet).
5. Return ONLY a single valid JSON object with these exact keys:
{
  "project_name": "string",
  "docket_or_permit_id": "string or null",
  "applicant": "string or null",
  "county": "string or null",
  "parcel_ids": ["string"],
  "hearing_or_deadline": {"value": "string or null", "page": 1, "quote": "short quote"},
  "total_acres": {"value": 80.18, "page": 22, "quote": "short quote"},
  "wetland_acres_total": {"value": null, "page": null, "quote": ""},
  "wetland_fill_acres": {"value": null, "page": null, "quote": ""},
  "proposed_load_mw": {"value": null, "page": null, "quote": ""},
  "cooling_system_type": {"value": null, "page": null, "quote": ""},
  "estimated_water_mgd": {"value": null, "page": null, "quote": ""},
  "backup_diesel_generators": {"value": null, "page": null, "quote": ""},
  "air_emissions_summary": {"value": null, "page": null, "quote": ""},
  "stormwater_and_buffer_notes": {"value": "string or null", "page": null, "quote": ""},
  "noise_and_lighting_notes": {"value": null, "page": null, "quote": ""},
  "ecological_red_flags": ["string with [Page N]"],
  "missing_disclosures": ["string"]
}"""


def _call_ollama_json(
    system_prompt: str,
    user_prompt: str,
    schema: dict | None,
    ai_config: AIConfig,
    client: httpx.Client | None = None,
    enforce_schema: bool = False,
) -> dict:
    url = f"{ai_config.ollama_host.rstrip('/')}/api/chat"
    body = {
        "model": ai_config.model,
        "stream": False,
        "format": schema if (enforce_schema and schema) else "json",
        "options": {"temperature": ai_config.temperature, "num_ctx": 8192},
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
    }
    own_client = client is None
    http = client or httpx.Client(timeout=180.0)
    try:
        resp = http.post(url, json=body)
        resp.raise_for_status()
        data = resp.json()
        content = (data.get("message") or {}).get("content") or "{}"
        return json.loads(content)
    except httpx.ConnectError as exc:
        raise RuntimeError(
            f"Could not connect to local Ollama at {ai_config.ollama_host}. "
            f"Start it with `ollama serve` (or `brew services start ollama`) and ensure `{ai_config.model}` is pulled."
        ) from exc
    finally:
        if own_client:
            http.close()


def extract_permit_facts(
    document_path: str | Path,
    ai_config: AIConfig,
    case_query: str | None = None,
    client: httpx.Client | None = None,
) -> PermitExtraction:
    """Extract cited ecological & technical permit specs from a PDF/text filing via local Ollama."""
    doc_path = Path(document_path).expanduser().resolve()
    all_pages = load_document_pages(doc_path)
    if not all_pages:
        raise ValueError(f"No readable text found in document: {doc_path}")

    scoped_pages = filter_pages_by_case(all_pages, case_query) if case_query else all_pages
    selected_pages = select_high_signal_pages(scoped_pages, max_pages=ai_config.max_pages_to_analyze)
    regex_parcels = extract_candidate_parcel_ids(selected_pages)
    case_note = f"Target docket/case filter: {case_query}\n" if case_query else ""
    prompt_body = (
        f"Document filename: {doc_path.name}\n"
        f"{case_note}"
        f"Total pages: {len(all_pages)} (showing {len(selected_pages)} highest-signal pages).\n\n"
        f"{format_pages_for_prompt(selected_pages)}"
    )

    raw_json = _call_ollama_json(
        system_prompt=EXTRACTION_SYSTEM_PROMPT,
        user_prompt=prompt_body,
        schema=_ExtractionPayload.model_json_schema(),
        ai_config=ai_config,
        client=client,
    )
    payload = _ExtractionPayload.model_validate(raw_json)

    # Merge deterministic regex parcel IDs with LLM-extracted parcel IDs
    merged_parcels: list[str] = []
    for pid in [*payload.parcel_ids, *regex_parcels]:
        cleaned = str(pid).strip()
        if cleaned and cleaned not in merged_parcels:
            merged_parcels.append(cleaned)

    return PermitExtraction(
        source_file=doc_path.name,
        total_pages=len(all_pages),
        pages_analyzed=[p.page_num for p in selected_pages],
        project_name=payload.project_name,
        docket_or_permit_id=payload.docket_or_permit_id,
        applicant=payload.applicant,
        county=payload.county,
        parcel_ids=merged_parcels,
        hearing_or_deadline=_clean_fact(payload.hearing_or_deadline),
        total_acres=_clean_fact(payload.total_acres),
        wetland_acres_total=_clean_fact(payload.wetland_acres_total),
        wetland_fill_acres=_clean_fact(payload.wetland_fill_acres),
        proposed_load_mw=_clean_fact(payload.proposed_load_mw),
        cooling_system_type=_clean_fact(payload.cooling_system_type),
        estimated_water_mgd=_clean_fact(payload.estimated_water_mgd),
        backup_diesel_generators=_clean_fact(payload.backup_diesel_generators),
        air_emissions_summary=_clean_fact(payload.air_emissions_summary),
        stormwater_and_buffer_notes=_clean_fact(payload.stormwater_and_buffer_notes),
        noise_and_lighting_notes=_clean_fact(payload.noise_and_lighting_notes),
        ecological_red_flags=payload.ecological_red_flags,
        missing_disclosures=payload.missing_disclosures,
        model_used=f"{ai_config.provider}/{ai_config.model}",
    )
