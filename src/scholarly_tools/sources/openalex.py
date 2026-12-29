"""OpenAlex: works, citations, references, authors, venues."""

from __future__ import annotations

from typing import Any

from .._envelope import envelope
from .._http import build_url, get_json, mailto
from .._util import abstract_from_inverted_index, clean_text, compact, normalize_doi

BASE = "https://api.openalex.org"
DOCS = "https://docs.openalex.org/"
SELECT = (
    "id,doi,display_name,publication_year,publication_date,authorships,primary_location,"
    "type,cited_by_count,open_access,best_oa_location,abstract_inverted_index"
)
SORTS = {
    "relevance": "relevance_score:desc",
    "cited": "cited_by_count:desc",
    "cited_by_count": "cited_by_count:desc",
    "newest": "publication_date:desc",
    "pub_date": "publication_date:desc",
    "oldest": "publication_date:asc",
}


def _params(extra: dict[str, Any]) -> dict[str, Any]:
    params = dict(extra)
    if mailto():
        params["mailto"] = mailto()
    return params


def _authors(work: dict[str, Any], limit: int = 12) -> list[str]:
    names = []
    for authorship in work.get("authorships") or []:
        name = clean_text(((authorship or {}).get("author") or {}).get("display_name"))
        if name:
            names.append(name)
    return names[:limit]


def record(work: dict[str, Any], *, include_abstract: bool = True) -> dict[str, Any]:
    if not isinstance(work, dict) or not work:
        return {}
    location = work.get("primary_location") or {}
    venue = (location.get("source") or {}) if isinstance(location, dict) else {}
    oa = work.get("open_access") or {}
    best = work.get("best_oa_location") or {}
    return compact(
        source="openalex",
        id=(work.get("id") or "").rsplit("/", 1)[-1] or None,
        doi=normalize_doi(work.get("doi")),
        title=clean_text(work.get("display_name") or work.get("title")),
        abstract=abstract_from_inverted_index(work.get("abstract_inverted_index")) if include_abstract else None,
        year=work.get("publication_year"),
        date=work.get("publication_date"),
        authors=_authors(work),
        venue=clean_text(venue.get("display_name")),
        type=work.get("type"),
        cited_by_count=work.get("cited_by_count"),
        open_access=compact(
            is_oa=oa.get("is_oa"),
            status=oa.get("oa_status"),
            url=best.get("pdf_url") or oa.get("oa_url"),
        ),
        url=work.get("id"),
    )


def _work_id(value: str) -> str:
    text = value.strip()
    doi = normalize_doi(text)
    if doi and text.lower().startswith(("10.", "doi:", "https://doi.org", "http://doi.org", "http://dx.doi.org")):
        return f"doi:{doi}"
    return text


def _filter_id(value: str) -> str:
    """OpenAlex filters such as ``cites:`` need a bare work ID, never ``doi:...``."""
    ident = _work_id(value)
    if not ident.lower().startswith("doi:"):
        return ident.rsplit("/", 1)[-1]
    payload = get_json(build_url(f"{BASE}/works/{ident}", _params({"select": "id"})))
    resolved = payload.get("id") or ""
    return resolved.rsplit("/", 1)[-1] or ident


def search(
    query: str,
    limit: int = 10,
    sort: str | None = None,
    *,
    open_access_only: bool = False,
    from_date: str | None = None,
    to_date: str | None = None,
    work_type: str | None = None,
) -> dict[str, Any]:
    filters = []
    if open_access_only:
        filters.append("is_oa:true")
    if from_date:
        filters.append(f"from_publication_date:{from_date}")
    if to_date:
        filters.append(f"to_publication_date:{to_date}")
    if work_type:
        filters.append(f"type:{work_type}")
    params: dict[str, Any] = {
        "search": query,
        "per-page": max(1, min(int(limit), 50)),
        "select": SELECT,
    }
    if sort:
        params["sort"] = SORTS.get(sort.lower(), sort)
    if filters:
        params["filter"] = ",".join(filters)
    url = build_url(f"{BASE}/works", _params(params))
    payload = get_json(url)
    results = [record(work) for work in payload.get("results") or []]
    return envelope(
        "openalex",
        "search",
        query,
        results,
        total=payload.get("meta", {}).get("count", len(results)),
        endpoints=[url],
        docs=[DOCS],
    )


def get_work(identifier: str) -> dict[str, Any]:
    identifier = _work_id(identifier)
    url = build_url(f"{BASE}/works/{identifier}", _params({"select": SELECT}))
    payload = get_json(url)
    return envelope("openalex", "get", identifier, [record(payload)], total=1, endpoints=[url], docs=[DOCS])


def citations(identifier: str, limit: int = 10, sort: str | None = None) -> dict[str, Any]:
    url = build_url(
        f"{BASE}/works",
        _params(
            {
                "filter": f"cites:{_filter_id(identifier)}",
                "per-page": max(1, min(int(limit), 50)),
                "select": SELECT,
                "sort": SORTS.get((sort or "cited").lower(), sort),
            }
        ),
    )
    payload = get_json(url)
    results = [record(work) for work in payload.get("results") or []]
    return envelope(
        "openalex",
        "citations",
        identifier,
        results,
        total=payload.get("meta", {}).get("count", len(results)),
        endpoints=[url],
        docs=[DOCS],
    )


def references(identifier: str, limit: int = 25) -> dict[str, Any]:
    work_url = build_url(f"{BASE}/works/{_work_id(identifier)}", _params({"select": "id,referenced_works"}))
    work = get_json(work_url)
    refs = [ref.rsplit("/", 1)[-1] for ref in work.get("referenced_works") or []]
    if not refs:
        return envelope("openalex", "references", identifier, [], total=0, endpoints=[work_url], docs=[DOCS])
    wanted = refs[: max(1, min(int(limit), 50))]
    url = build_url(
        f"{BASE}/works",
        _params({"filter": "openalex_id:" + "|".join(wanted), "per-page": len(wanted), "select": SELECT}),
    )
    payload = get_json(url)
    by_id = {((item.get("id") or "").rsplit("/", 1)[-1]): item for item in payload.get("results") or []}
    results = [record(by_id[ref]) for ref in wanted if ref in by_id]
    return envelope(
        "openalex",
        "references",
        identifier,
        results,
        total=len(refs),
        endpoints=[work_url, url],
        docs=[DOCS],
    )


def search_authors(query: str, limit: int = 10) -> dict[str, Any]:
    url = build_url(
        f"{BASE}/authors",
        _params(
            {
                "search": query,
                "per-page": max(1, min(int(limit), 50)),
                "select": "id,display_name,works_count,cited_by_count,orcid,last_known_institutions",
            }
        ),
    )
    payload = get_json(url)
    results = []
    for author in payload.get("results") or []:
        institutions = [
            clean_text((inst or {}).get("display_name")) for inst in author.get("last_known_institutions") or []
        ]
        results.append(
            compact(
                source="openalex",
                id=(author.get("id") or "").rsplit("/", 1)[-1],
                name=clean_text(author.get("display_name")),
                works_count=author.get("works_count"),
                cited_by_count=author.get("cited_by_count"),
                orcid=author.get("orcid"),
                institutions=[name for name in institutions if name],
                url=author.get("id"),
            )
        )
    return envelope(
        "openalex",
        "authors",
        query,
        results,
        total=payload.get("meta", {}).get("count", len(results)),
        endpoints=[url],
        docs=[DOCS],
    )


def search_venues(query: str, limit: int = 10) -> dict[str, Any]:
    url = build_url(
        f"{BASE}/sources",
        _params({"search": query, "per-page": max(1, min(int(limit), 50))}),
    )
    payload = get_json(url)
    results = [
        compact(
            source="openalex",
            id=(venue.get("id") or "").rsplit("/", 1)[-1],
            name=clean_text(venue.get("display_name")),
            type=venue.get("type"),
            works_count=venue.get("works_count"),
            publisher=clean_text(venue.get("host_organization_name")),
            issn=venue.get("issn"),
            url=venue.get("id"),
        )
        for venue in payload.get("results") or []
    ]
    return envelope(
        "openalex",
        "venues",
        query,
        results,
        total=payload.get("meta", {}).get("count", len(results)),
        endpoints=[url],
        docs=[DOCS],
    )
