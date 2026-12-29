"""bioRxiv / medRxiv preprint details and recently published links."""

from __future__ import annotations

from typing import Any

from .._envelope import envelope
from .._http import build_url, get_json
from .._util import clean_text, compact, normalize_doi, year_of

BASE = "https://api.biorxiv.org"
DOCS = "https://api.biorxiv.org/"
SERVERS = ("biorxiv", "medrxiv")


def _record(item: dict[str, Any], server: str) -> dict[str, Any]:
    doi = normalize_doi(item.get("doi"))
    published = clean_text(item.get("published"))
    authors = [name.strip() for name in str(item.get("authors") or "").split(";") if name.strip()]
    return compact(
        source=server,
        id=doi,
        doi=doi,
        title=clean_text(item.get("title")),
        abstract=clean_text(item.get("abstract")),
        year=year_of(item.get("date")),
        date=item.get("date"),
        version=item.get("version"),
        authors=authors[:12],
        venue=clean_text(item.get("category")) or server,
        type="preprint",
        published=published,
        published_doi=normalize_doi(item.get("published_doi")),
        server=server,
        license=item.get("license"),
        url=f"https://www.{server}.org/content/{doi}" if doi else None,
        open_access=compact(is_oa=True, url=f"https://www.{server}.org/content/{doi}.full.pdf" if doi else None),
    )


def _details(payload: dict[str, Any], server: str, query: str, mode: str, endpoints: list[str]) -> dict[str, Any]:
    messages = payload.get("messages") or []
    status = messages[0].get("status") if messages and isinstance(messages[0], dict) else None
    results = [_record(item, server) for item in payload.get("collection") or []]
    note = None
    if status and status != "ok":
        note = f"{server} API status: {status}"
    return envelope(server, mode, query, results, total=len(results), endpoints=endpoints, docs=[DOCS], note=note)


def get(doi: str, server: str = "biorxiv") -> dict[str, Any]:
    server = server.lower()
    if server not in SERVERS:
        raise ValueError(f"server must be one of {SERVERS}")
    clean = normalize_doi(doi) or doi
    url = f"{BASE}/details/{server}/{clean}"
    return _details(get_json(url), server, clean, "get", [url])


def listing(server: str, start: str, end: str, limit: int = 25) -> dict[str, Any]:
    server = server.lower()
    if server not in SERVERS:
        raise ValueError(f"server must be one of {SERVERS}")
    url = build_url(f"{BASE}/details/{server}/{start}/{end}/0", {})
    payload = get_json(url)
    payload["collection"] = (payload.get("collection") or [])[: max(1, int(limit))]
    return _details(payload, server, f"{start}..{end}", "listing", [url])


def published_links(doi: str, server: str = "biorxiv") -> dict[str, Any]:
    server = server.lower()
    if server not in SERVERS:
        raise ValueError(f"server must be one of {SERVERS}")
    clean = normalize_doi(doi) or doi
    url = f"{BASE}/pubs/{server}/{clean}"
    payload = get_json(url)
    results = [
        compact(
            preprint_doi=clean,
            server=server,
            published_doi=normalize_doi(item.get("published_doi")),
            published_journal=clean_text(item.get("published_journal")),
            published_date=item.get("published_date"),
            url=f"https://doi.org/{normalize_doi(item.get('published_doi'))}" if item.get("published_doi") else None,
        )
        for item in payload.get("collection") or []
    ]
    return envelope(server, "published", clean, results, total=len(results), endpoints=[url], docs=[DOCS])
