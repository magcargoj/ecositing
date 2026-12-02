"""Page-aware PDF/text reader with frugal deterministic relevance pre-filtering."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

from pypdf import PdfReader

# Weighted environmental & permitting keywords used to prioritize high-signal pages
KEYWORD_WEIGHTS: dict[str, int] = {
    "wetland": 5,
    "pocosin": 6,
    "401": 4,
    "404": 4,
    "parcel": 5,
    "tax parcel": 6,
    "acre": 3,
    "data center": 7,
    "datacenter": 7,
    "megawatt": 6,
    "mw": 3,
    "cooling": 6,
    "evaporative": 6,
    "closed-loop": 5,
    "water": 3,
    "mgd": 6,
    "gallons per day": 6,
    "gpd": 5,
    "groundwater": 5,
    "generator": 6,
    "diesel": 6,
    "nox": 5,
    "pm2.5": 5,
    "title v": 5,
    "stormwater": 4,
    "impervious": 4,
    "riparian": 5,
    "buffer": 3,
    "flood": 3,
    "public hearing": 5,
    "public comment": 5,
    "comment period": 5,
    "deadline": 4,
    "endangered": 5,
    "threatened": 4,
    "woodpecker": 6,
    "flytrap": 6,
    "habitat": 4,
    "easement": 4,
    "noise": 3,
    "decibel": 4,
    "dba": 4,
}

# Matches NC county parcel IDs (commonly 8–10 digits, e.g., 22700001 or 2270000901) near parcel keywords
PARCEL_CONTEXT_RE = re.compile(
    r"(?:parcel(?:s|\s+id|\s+no\.?|\s+number)?|pin|tax\s+id)[:\s#\-]*([0-9A-Z,\s&and\-]{6,60})",
    re.IGNORECASE,
)
PARCEL_TOKEN_RE = re.compile(r"\b\d{7,12}\b")


@dataclass
class PageChunk:
    page_num: int
    text: str
    score: int = 0
    matched_keywords: list[str] = field(default_factory=list)


def _score_page_text(text: str) -> tuple[int, list[str]]:
    lower = text.lower()
    score = 0
    matched: list[str] = []
    for kw, weight in KEYWORD_WEIGHTS.items():
        if kw in lower:
            score += weight
            matched.append(kw)
    return score, matched


def load_document_pages(path: str | Path) -> list[PageChunk]:
    """Read a PDF (or plain text/Markdown notice) into 1-indexed scored PageChunks."""
    doc_path = Path(path).expanduser().resolve()
    if not doc_path.exists():
        raise FileNotFoundError(f"Permit document not found: {doc_path}")

    pages: list[PageChunk] = []
    if doc_path.suffix.lower() == ".pdf":
        reader = PdfReader(str(doc_path))
        for idx, page in enumerate(reader.pages, start=1):
            raw_text = (page.extract_text() or "").strip()
            if not raw_text:
                continue
            score, matched = _score_page_text(raw_text)
            pages.append(PageChunk(page_num=idx, text=raw_text, score=score, matched_keywords=matched))
    else:
        raw_text = doc_path.read_text(encoding="utf-8")
        # Split on form-feed or "--- Page" markers if present, else treat as 1 page
        chunks = re.split(r"\f|\n===+\s*Page\s*\d+\s*===+\n", raw_text)
        for idx, chunk in enumerate(chunks, start=1):
            cleaned = chunk.strip()
            if not cleaned:
                continue
            score, matched = _score_page_text(cleaned)
            pages.append(PageChunk(page_num=idx, text=cleaned, score=score, matched_keywords=matched))

    return pages


def filter_pages_by_case(pages: list[PageChunk], case_query: str) -> list[PageChunk]:
    """Focus a multi-case county agenda packet on pages matching a specific case/docket ID."""
    q = case_query.strip().lower()
    if not q:
        return pages

    def _is_mailing_list(text: str) -> bool:
        low = text.lower()
        return "name 1" in low and "name 2" in low and "address" in low

    def _starts_new_item(text: str) -> bool:
        head = text[:260].lower()
        return "action agenda item" in head or "conditional rezoning staff report" in head

    matching_indices = [
        idx for idx, p in enumerate(pages)
        if q in p.text.lower() and p.page_num > 1 and not _is_mailing_list(p.text)
    ]
    if not matching_indices:
        matching_indices = [idx for idx, p in enumerate(pages) if q in p.text.lower()]
    if not matching_indices:
        return pages

    selected_idx: set[int] = set()
    for idx in matching_indices:
        selected_idx.add(idx)
        # Include immediate continuation page unless it starts a new agenda item or mailing list
        if idx + 1 < len(pages):
            nxt = pages[idx + 1]
            if not _is_mailing_list(nxt.text) and (q in nxt.text.lower() or not _starts_new_item(nxt.text)):
                selected_idx.add(idx + 1)

    return [pages[i] for i in sorted(selected_idx)]


def select_high_signal_pages(pages: list[PageChunk], max_pages: int = 12) -> list[PageChunk]:
    """Frugally select cover page + highest ecological/permitting signal pages in reading order."""
    if len(pages) <= max_pages:
        return pages

    selected: dict[int, PageChunk] = {}
    # Always preserve page 1 (title, docket ID, applicant, hearing notice)
    selected[pages[0].page_num] = pages[0]

    ranked = sorted(pages[1:], key=lambda p: (-p.score, p.page_num))
    for p in ranked:
        if len(selected) >= max_pages:
            break
        selected[p.page_num] = p

    return [selected[k] for k in sorted(selected)]


def extract_candidate_parcel_ids(pages: list[PageChunk]) -> list[str]:
    """Deterministically pull candidate 7–12 digit county tax parcel IDs from permit text."""
    found: list[str] = []
    seen: set[str] = set()
    for p in pages:
        for ctx_match in PARCEL_CONTEXT_RE.finditer(p.text):
            snippet = ctx_match.group(1)
            for tok in PARCEL_TOKEN_RE.findall(snippet):
                if tok not in seen:
                    seen.add(tok)
                    found.append(tok)
    return found


def format_pages_for_prompt(pages: list[PageChunk], max_chars_per_page: int = 3500) -> str:
    """Render selected pages with explicit [Page N] markers for mandatory LLM citations."""
    blocks: list[str] = []
    for p in pages:
        text = p.text[:max_chars_per_page]
        blocks.append(f"=== [Page {p.page_num}] ===\n{text}")
    return "\n\n".join(blocks)
