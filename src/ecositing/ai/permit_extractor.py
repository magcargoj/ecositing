"""Local-first Ollama structured permit & zoning PDF extractor with mandatory page citations."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
from pydantic import BaseModel, Field

from ecositing.ai.pdf_reader import (
    extract_candidate_parcel_ids,
    format_pages_for_prompt,
    load_document_pages,
    select_high_signal_pages,
)
from ecositing.models import AIConfig, CitedFact, PermitExtraction


class _ExtractionPayload(BaseModel):
    """Structured JSON schema enforced by Ollama's native structured output mode."""

    project_name: str
    docket_or_permit_id: str | None
    applicant: str | None
    county: str | None
    parcel_ids: list[str]
    hearing_or_deadline: CitedFact
    total_acres: CitedFact
    wetland_acres_total: CitedFact
    wetland_fill_acres: CitedFact
    proposed_load_mw: CitedFact
    cooling_system_type: CitedFact
    estimated_water_mgd: CitedFact
    backup_diesel_generators: CitedFact
    air_emissions_summary: CitedFact
    stormwater_and_buffer_notes: CitedFact
    noise_and_lighting_notes: CitedFact
    ecological_red_flags: list[str]
    missing_disclosures: list[str]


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
5. Return strictly valid JSON matching the requested schema."""


def _call_ollama_json(
    system_prompt: str,
    user_prompt: str,
    schema: dict,
    ai_config: AIConfig,
    client: httpx.Client | None = None,
) -> dict:
    url = f"{ai_config.ollama_host.rstrip('/')}/api/chat"
    body = {
        "model": ai_config.model,
        "stream": False,
        "format": schema,
        "options": {"temperature": ai_config.temperature},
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
    client: httpx.Client | None = None,
) -> PermitExtraction:
    """Extract cited ecological & technical permit specs from a PDF/text filing via local Ollama."""
    doc_path = Path(document_path).expanduser().resolve()
    all_pages = load_document_pages(doc_path)
    if not all_pages:
        raise ValueError(f"No readable text found in document: {doc_path}")

    selected_pages = select_high_signal_pages(all_pages, max_pages=ai_config.max_pages_to_analyze)
    regex_parcels = extract_candidate_parcel_ids(all_pages)
    prompt_body = (
        f"Document filename: {doc_path.name}\n"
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
