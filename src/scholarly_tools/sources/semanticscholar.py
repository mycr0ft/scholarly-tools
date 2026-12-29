"""Semantic Scholar Graph API: search, lookup, citations."""

from __future__ import annotations

import os
from typing import Any

from .._envelope import envelope
from .._http import build_url, get_json
from .._util import clean_text, compact, normalize_doi

BASE = "https://api.semanticscholar.org/graph/v1"
DOCS = "https://api.semanticscholar.org/api-docs/graph"
FIELDS = (
    "paperId,title,abstract,year,publicationDate,venue,publicationVenue,authors,externalIds,"
    "citationCount,referenceCount,openAccessPdf,publicationTypes,isRetracted"
)
SORTS = {"cited": "citationCount:desc", "cited_by_count": "citationCount:desc", "newest": "publicationDate:desc"}


def _headers() -> dict[str, str]:
    key = os.environ.get("SEMANTIC_SCHOLAR_API_KEY", "").strip()
    return {"x-api-key": key} if key else {}


def record(paper: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(paper, dict):
        return {}
    ext = paper.get("externalIds") or {}
    oa = paper.get("openAccessPdf") or {}
    paper_id = paper.get("paperId")
    venue = paper.get("publicationVenue") or {}
    types = paper.get("publicationTypes") or []
    return compact(
        source="semanticscholar",
        id=paper_id,
        doi=normalize_doi(ext.get("DOI")),
        pmid=ext.get("PubMed"),
        arxiv_id=ext.get("ArXiv"),
        title=clean_text(paper.get("title")),
        abstract=clean_text(paper.get("abstract")),
        year=paper.get("year"),
        date=paper.get("publicationDate"),
        authors=[clean_text((a or {}).get("name")) for a in paper.get("authors") or [] if (a or {}).get("name")][:12],
        venue=clean_text(venue.get("name") or paper.get("venue")),
        type=types[0] if types else None,
        cited_by_count=paper.get("citationCount"),
        reference_count=paper.get("referenceCount"),
        is_retracted=paper.get("isRetracted"),
        open_access=compact(is_oa=bool(oa.get("url")), url=oa.get("url")),
        url=f"https://www.semanticscholar.org/paper/{paper_id}" if paper_id else None,
    )


def search(query: str, limit: int = 10, sort: str | None = None, *, year: str | None = None) -> dict[str, Any]:
    params = {"query": query, "limit": max(1, min(int(limit), 100)), "fields": FIELDS}
    if year:
        params["year"] = year
    if sort and sort.lower() in SORTS:
        url = build_url(f"{BASE}/paper/search/bulk", {**params, "sort": SORTS[sort.lower()]})
        payload = get_json(url, headers=_headers())
        data = payload.get("data") or []
        if not data:  # bulk needs a broader query; fall back to standard relevance search
            url = build_url(f"{BASE}/paper/search", params)
            payload = get_json(url, headers=_headers())
            data = payload.get("data") or []
        results = [record(paper) for paper in data[:limit]]
        return envelope(
            "semanticscholar",
            "search",
            query,
            results,
            total=payload.get("total", len(results)),
            endpoints=[url],
            docs=[DOCS, "https://www.semanticscholar.org/product/api/license"],
        )
    url = build_url(f"{BASE}/paper/search", params)
    payload = get_json(url, headers=_headers())
    results = [record(paper) for paper in payload.get("data") or []]
    return envelope(
        "semanticscholar",
        "search",
        query,
        results,
        total=payload.get("total", len(results)),
        endpoints=[url],
        docs=[DOCS, "https://www.semanticscholar.org/product/api/license"],
    )


def _paper_ref(identifier: str) -> str:
    text = identifier.strip()
    lower = text.lower()
    for prefix in ("doi:", "pmid:", "arxiv:", "url:", "corpusid:"):
        if lower.startswith(prefix):
            return text
    if lower.startswith("http"):
        return text
    if lower.startswith("10."):
        return f"DOI:{text}"
    if lower.startswith("pmc"):
        return f"PMCID:{text.upper()}"
    if text.isdigit():
        return f"PMID:{text}"
    if "." in text and text[0].isdigit() and len(text.split(".")[0]) == 4:
        return f"ARXIV:{text}"
    return text


def get(identifier: str) -> dict[str, Any]:
    ref = _paper_ref(identifier)
    url = build_url(f"{BASE}/paper/{ref}", {"fields": FIELDS})
    payload = get_json(url, headers=_headers())
    return envelope("semanticscholar", "get", identifier, [record(payload)], total=1, endpoints=[url], docs=[DOCS])


def citations(identifier: str, limit: int = 10) -> dict[str, Any]:
    ref = _paper_ref(identifier)
    url = build_url(
        f"{BASE}/paper/{ref}/citations",
        {"fields": "title,abstract,year,venue,authors,externalIds,citationCount,openAccessPdf,publicationDate,publicationTypes",
         "limit": max(1, min(int(limit), 100))},
    )
    payload = get_json(url, headers=_headers())
    results = [record((entry or {}).get("citingPaper") or {}) for entry in payload.get("data") or []]
    return envelope("semanticscholar", "citations", identifier, results, total=len(results), endpoints=[url], docs=[DOCS])


def references(identifier: str, limit: int = 20) -> dict[str, Any]:
    ref = _paper_ref(identifier)
    url = build_url(
        f"{BASE}/paper/{ref}/references",
        {"fields": "title,abstract,year,venue,authors,externalIds,citationCount,openAccessPdf,publicationDate,publicationTypes",
         "limit": max(1, min(int(limit), 100))},
    )
    payload = get_json(url, headers=_headers())
    results = [record((entry or {}).get("citedPaper") or {}) for entry in payload.get("data") or []]
    return envelope("semanticscholar", "references", identifier, results, total=len(results), endpoints=[url], docs=[DOCS])
