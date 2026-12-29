"""arXiv Atom API. Supports topic search as well as ID lookup."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

from .._envelope import envelope
from .._http import RateLimiter, build_url, get_text
from .._util import clean_text, compact, normalize_doi, year_of

BASE = "https://export.arxiv.org/api/query"
API_DOCS = "https://info.arxiv.org/help/api/user-manual.html"
TERMS = "https://info.arxiv.org/help/api/tou.html"
NS = {"atom": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}
SORT_BY = {"relevance": "relevance", "newest": "submittedDate", "submitted": "submittedDate", "updated": "lastUpdatedDate"}
_FIELD_RE = re.compile(r"\b(?:all|ti|au|abs|co|jr|cat|rn|id):")
_ARXIV_ID_RE = re.compile(r"(\d{4}\.\d{4,5})(v\d+)?")


def _limiter() -> RateLimiter:
    # arXiv asks for one request every three seconds.
    return RateLimiter(3.0)


_LIMITER = RateLimiter(3.0)


def _atom_text(node: ET.Element | None) -> str | None:
    if node is None:
        return None
    return clean_text("".join(node.itertext()))


def _entry(entry: ET.Element) -> dict[str, Any]:
    raw_id = _atom_text(entry.find("atom:id", NS)) or ""
    match = _ARXIV_ID_RE.search(raw_id)
    arxiv_id = match.group(0) if match else raw_id.rsplit("/abs/", 1)[-1]
    links = {link.get("title") or link.get("rel"): link.get("href") for link in entry.findall("atom:link", NS)}
    authors = [_atom_text(author.find("atom:name", NS)) for author in entry.findall("atom:author", NS)]
    categories = [cat.get("term") for cat in entry.findall("atom:category", NS)]
    doi = _atom_text(entry.find("arxiv:doi", NS))
    journal_ref = _atom_text(entry.find("arxiv:journal_ref", NS))
    published = _atom_text(entry.find("atom:published", NS))
    comment = _atom_text(entry.find("arxiv:comment", NS))
    return compact(
        source="arxiv",
        id=arxiv_id,
        arxiv_id=arxiv_id,
        doi=normalize_doi(doi),
        title=clean_text(_atom_text(entry.find("atom:title", NS))),
        abstract=_atom_text(entry.find("atom:summary", NS)),
        year=year_of(published),
        date=(published or "")[:10] or None,
        updated=(_atom_text(entry.find("atom:updated", NS)) or "")[:10] or None,
        authors=[name for name in authors if name][:12],
        venue=journal_ref,
        journal_ref=journal_ref,
        comment=comment,
        categories=[term for term in categories if term],
        url=links.get("alternate") or (f"https://arxiv.org/abs/{arxiv_id}" if arxiv_id else None),
        pdf_url=links.get("pdf") or (f"https://arxiv.org/pdf/{arxiv_id}" if arxiv_id else None),
        open_access=compact(is_oa=True, url=f"https://arxiv.org/pdf/{arxiv_id}" if arxiv_id else None),
    )


def _parse(xml_text: str) -> tuple[list[dict[str, Any]], int]:
    root = ET.fromstring(xml_text)
    total_node = root.find("opensearch:totalResults", {"opensearch": "http://a9.com/-/spec/opensearch/1.1/"})
    try:
        total = int(total_node.text) if total_node is not None and total_node.text else 0
    except ValueError:
        total = 0
    entries = [_entry(entry) for entry in root.findall("atom:entry", NS)]
    return entries, max(total, len(entries))


def search(query: str, limit: int = 10, sort: str | None = None) -> dict[str, Any]:
    search_query = query if _FIELD_RE.search(query) else f'all:"{query}"'
    params: dict[str, Any] = {
        "search_query": search_query,
        "start": 0,
        "max_results": max(1, min(int(limit), 50)),
    }
    if sort:
        params["sortBy"] = SORT_BY.get(sort.lower(), "relevance")
        params["sortOrder"] = "descending"
    url = build_url(BASE, params)
    _LIMITER.wait()
    entries, total = _parse(get_text(url))
    return envelope("arxiv", "search", query, entries[:limit], total=total, endpoints=[url], docs=[API_DOCS, TERMS])


def get(identifiers: str | list[str], limit: int = 10) -> dict[str, Any]:
    ids = identifiers if isinstance(identifiers, list) else re.split(r"[,\s]+", identifiers.strip())
    ids = [re.sub(r"^arxiv:", "", item.strip(), flags=re.IGNORECASE) for item in ids if item.strip()]
    url = build_url(BASE, {"id_list": ",".join(ids[:50]), "max_results": max(len(ids), min(int(limit), 50))})
    _LIMITER.wait()
    entries, total = _parse(get_text(url))
    return envelope("arxiv", "get", ",".join(ids), entries, total=total or len(entries), endpoints=[url], docs=[API_DOCS, TERMS])
