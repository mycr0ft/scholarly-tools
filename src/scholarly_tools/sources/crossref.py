"""Crossref: DOI metadata, bibliographic search, BibTeX, retraction status."""

from __future__ import annotations

from typing import Any

from .._envelope import envelope
from .._http import build_url, get_json, get_text, mailto
from .._util import clean_text, compact, first, normalize_doi, year_of

BASE = "https://api.crossref.org/works"
DOCS = "https://api.crossref.org/swagger-ui/index.html"
RETRACTION_TYPES = {"retraction", "withdrawal"}


def _params(extra: dict[str, Any]) -> dict[str, Any]:
    params = dict(extra)
    if mailto():
        params["mailto"] = mailto()
    return params


def _authors(message: dict[str, Any]) -> list[str]:
    names = []
    for author in message.get("author") or []:
        if not isinstance(author, dict):
            continue
        family, given = (author.get("family") or "").strip(), (author.get("given") or "").strip()
        name = f"{family}, {given}" if family and given else family or given or (author.get("name") or "").strip()
        if name:
            names.append(name)
    return names[:12]


def _is_retracted(message: dict[str, Any]) -> bool:
    if (message.get("type") or "").lower() in RETRACTION_TYPES:
        return True
    for update in message.get("update-to") or []:
        if isinstance(update, dict) and (update.get("type") or "").lower() in RETRACTION_TYPES:
            return True
    relation = message.get("relation") or {}
    for key in ("is-retracted-by", "is-withdrawn-by"):
        if relation.get(key):
            return True
    return False


def record(message: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(message, dict) or not message:
        return {}
    published = message.get("published") or message.get("issued") or {}
    parts = (published.get("date-parts") or [[None]])[0] or []
    date = "-".join(str(part).zfill(2) for part in parts if part is not None) if parts else None
    year = parts[0] if parts else None
    doi = normalize_doi(message.get("DOI"))
    return compact(
        source="crossref",
        id=doi or message.get("DOI"),
        doi=doi,
        title=clean_text(first(message.get("title") or [])),
        abstract=clean_text(message.get("abstract")),
        year=year or year_of(published.get("date-time")),
        date=date,
        authors=_authors(message),
        venue=clean_text(first(message.get("container-title") or [])),
        publisher=clean_text(message.get("publisher")),
        type=message.get("type"),
        cited_by_count=message.get("is-referenced-by-count"),
        is_retracted=_is_retracted(message) or None,
        license=[item.get("URL") for item in message.get("license") or [] if isinstance(item, dict)][:3] or None,
        url=f"https://doi.org/{doi}" if doi else message.get("URL"),
    )


def get(doi: str) -> dict[str, Any]:
    clean = normalize_doi(doi) or doi
    url = build_url(f"{BASE}/{clean}", _params({}))
    payload = get_json(url)
    return envelope("crossref", "get", clean, [record(payload.get("message") or {})], total=1, endpoints=[url], docs=[DOCS])


def search(
    query: str,
    limit: int = 10,
    *,
    from_date: str | None = None,
    to_date: str | None = None,
    work_type: str | None = None,
) -> dict[str, Any]:
    filters = []
    if from_date:
        filters.append(f"from-pub-date:{from_date}")
    if to_date:
        filters.append(f"until-pub-date:{to_date}")
    if work_type:
        filters.append(f"type:{work_type}")
    params: dict[str, Any] = {
        "query.bibliographic": query,
        "rows": max(1, min(int(limit), 100)),
        "select": "DOI,title,author,container-title,issued,published,type,publisher,abstract,is-referenced-by-count,update-to,relation,license,URL",
    }
    if filters:
        params["filter"] = ",".join(filters)
    url = build_url(BASE, _params(params))
    payload = get_json(url)
    message = payload.get("message") or {}
    results = [record(item) for item in message.get("items") or []]
    return envelope(
        "crossref",
        "search",
        query,
        results,
        total=message.get("total-results", len(results)),
        endpoints=[url],
        docs=[DOCS],
    )


def bibtex(doi: str) -> dict[str, Any]:
    clean = normalize_doi(doi) or doi
    url = f"{BASE}/{clean}/transform/application/x-bibtex"
    text = get_text(url, headers={"Accept": "application/x-bibtex"})
    return envelope(
        "crossref",
        "bibtex",
        clean,
        [{"doi": clean, "bibtex": text.strip()}],
        total=1,
        endpoints=[url],
        docs=[DOCS],
    )
