"""Unit tests for Phase 2 frugal PDF pre-filtering, Ollama extraction, and hearing briefs."""

from __future__ import annotations

import json

import httpx
import respx

from ecositing.ai.brief_generator import generate_public_comment_brief, write_hearing_packet
from ecositing.ai.pdf_reader import (
    PageChunk,
    extract_candidate_parcel_ids,
    load_document_pages,
    select_high_signal_pages,
)
from ecositing.ai.permit_extractor import extract_permit_facts
from ecositing.models import AIConfig


def test_frugal_page_prefilter_and_parcel_regex(tmp_path) -> None:
    # Build a 15-page synthetic notice where page 1 is cover, pages 2-13 are boilerplate, page 14 has wetland/parcel data
    pages_text = [
        "BRUNSWICK COUNTY PLANNING BOARD PUBLIC HEARING NOTICE\nProject: PD-184 Sunset Beach Tract\nHearing Date: January 12, 2027",
    ]
    for i in range(2, 14):
        pages_text.append(f"Standard procedural boilerplate section {i}. No environmental details here.")
    pages_text.append(
        "Environmental Summary: Tax Parcels 22700001 and 2270000901 cover 565.7 acres with 145 acres of forested pocosin wetlands and 18.4 acres of proposed wetland fill."
    )
    doc = tmp_path / "notice.txt"
    doc.write_text("\f".join(pages_text), encoding="utf-8")

    loaded = load_document_pages(doc)
    assert len(loaded) == 14

    selected = select_high_signal_pages(loaded, max_pages=3)
    selected_nums = [p.page_num for p in selected]
    # Must always keep page 1 (cover) and page 14 (high ecological signal)
    assert 1 in selected_nums
    assert 14 in selected_nums
    assert len(selected_nums) == 3

    parcels = extract_candidate_parcel_ids(loaded)
    assert parcels == ["22700001", "2270000901"]


@respx.mock
def test_ollama_permit_extraction_and_brief_generation(tmp_path) -> None:
    doc = tmp_path / "datacenter_notice.txt"
    doc.write_text(
        "PUBLIC NOTICE — Brunswick County Zoning & NC DEQ\n"
        "Applicant: Coastal Compute Partners LLC\n"
        "Tax Parcel ID: 22700001\n"
        "Public comment deadline: February 15, 2027.\f"
        "Site Plan Specs: 180 acres total, 65 MW proposed IT load, evaporative cooling towers requiring 1.2 MGD potable water, "
        "and 18 emergency backup diesel generators (2.5 MW each). Roughly 14 acres of pocosin wetland fill proposed.",
        encoding="utf-8",
    )

    ai_cfg = AIConfig(model="qwen2.5:7b", ollama_host="http://127.0.0.1:11434")

    extract_payload = {
        "project_name": "Coastal Compute Data Center",
        "docket_or_permit_id": "SUP-2027-04",
        "applicant": "Coastal Compute Partners LLC",
        "county": "Brunswick",
        "parcel_ids": ["22700001"],
        "hearing_or_deadline": {
            "value": "February 15, 2027",
            "page": 1,
            "quote": "Public comment deadline: February 15, 2027.",
        },
        "total_acres": {"value": 180, "page": 2, "quote": "180 acres total"},
        "wetland_acres_total": {"value": None, "page": None, "quote": ""},
        "wetland_fill_acres": {"value": 14, "page": 2, "quote": "14 acres of pocosin wetland fill proposed"},
        "proposed_load_mw": {"value": 65, "page": 2, "quote": "65 MW proposed IT load"},
        "cooling_system_type": {"value": "Evaporative cooling towers", "page": 2, "quote": "evaporative cooling towers"},
        "estimated_water_mgd": {"value": 1.2, "page": 2, "quote": "requiring 1.2 MGD potable water"},
        "backup_diesel_generators": {"value": "18 x 2.5 MW diesel generators", "page": 2, "quote": "18 emergency backup diesel generators"},
        "air_emissions_summary": {"value": None, "page": None, "quote": ""},
        "stormwater_and_buffer_notes": {"value": None, "page": None, "quote": ""},
        "noise_and_lighting_notes": {"value": None, "page": None, "quote": ""},
        "ecological_red_flags": [
            "Evaporative cooling draws 1.2 MGD potable water [Page 2].",
            "14 acres of pocosin wetland fill proposed [Page 2].",
        ],
        "missing_disclosures": [
            "Annual NOx and PM2.5 emissions from 18 backup diesel generators not disclosed.",
            "Property-line noise limits (dBA) and dark-sky lighting controls not disclosed.",
        ],
    }

    brief_payload = {
        "written_comment_markdown": "## Public Comment: Coastal Compute Data Center\n\nRequesting closed-loop cooling and wetland avoidance [Page 2].",
        "spoken_script_2min": "Good evening Commissioners. I am a Brunswick County resident with a background in Environmental Science. "
        "Page 2 of this application proposes 1.2 million gallons per day of evaporative potable water cooling and 14 acres of pocosin wetland fill. "
        "We respectfully request requiring closed-loop air cooling and full wetland avoidance before any approval.",
    }

    responses = iter(
        [
            httpx.Response(200, json={"message": {"content": json.dumps(extract_payload)}}),
            httpx.Response(200, json={"message": {"content": json.dumps(brief_payload)}}),
        ]
    )
    respx.post("http://127.0.0.1:11434/api/chat").mock(side_effect=lambda req: next(responses))

    extraction = extract_permit_facts(doc, ai_cfg)
    assert extraction.project_name == "Coastal Compute Data Center"
    assert extraction.parcel_ids == ["22700001"]
    assert extraction.estimated_water_mgd.value == 1.2
    assert extraction.estimated_water_mgd.page == 2
    assert len(extraction.missing_disclosures) == 2

    brief = generate_public_comment_brief(
        extraction=extraction,
        recipient_body="Brunswick County Board of Commissioners",
        ai_config=ai_cfg,
    )
    assert brief.word_count_spoken > 30
    assert "closed-loop" in brief.written_comment_markdown.lower()

    paths = write_hearing_packet(
        extraction=extraction,
        brief=brief,
        output_dir=tmp_path,
        slug="coastal-compute",
    )
    assert paths["hearing_packet_md"].exists()
    assert paths["extracted_json"].exists()
    packet_text = paths["hearing_packet_md"].read_text(encoding="utf-8")
    assert "Coastal Compute Data Center" in packet_text
    assert "Ready-to-Read 2-Minute Spoken Hearing Script" in packet_text
