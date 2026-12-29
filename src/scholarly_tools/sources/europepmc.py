"""Europe PMC: search over PubMed/PMC/preprints and open full text."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any

from .._envelope import envelope
from .._http import HTTPError, build_url, get_json, get_text
from .._util import clean_text, compact, truncate, year_of

BASE = "https://www.ebi.ac.uk/europepmc/webservices/rest"
DOCS = "https://europepmc.org/RestfulWebService"
JATS = "https://jats.nlm.nih.gov/"


def _authors(result: dict[str, Any]) -> list[str]:
    names = []
    for entry in ((result.get("authorList") or {}).get("author") or []):
        if not isinstance(entry, dict):
            continue
        name = entry.get("fullName") or " ".join(part for part in (entry.get("firstName"), entry.get("lastName")) if part)
        if name:
            names.append(name)
    if not names and result.get("authorString"):
        names = [part.strip() for part in str(result["authorString"]).rstrip(".").split(",") if part.strip()]
    return names[:12]


def record(result: dict[str, Any]) -> dict[str, Any]:
    pmcid = result.get("pmcid")
    return compact(
        source="europepmc",
        id=result.get("id"),
        pmid=result.get("pmid"),
        pmcid=pmcid,
        doi=result.get("doi"),
        title=clean_text(result.get("title")),
        abstract=clean_text(result.get("abstractText")),
        year=year_of(result.get("pubYear"), result.get("firstPublicationDate")),
        date=result.get("firstPublicationDate"),
        authors=_authors(result),
        venue=clean_text(result.get("journalTitle")),
        type=(result.get("pubTypeList") or {}).get("pubType", [None])[0]
        if isinstance(result.get("pubTypeList"), dict)
        else None,
        cited_by_count=result.get("citedByCount"),
        is_retracted=True if result.get("commentCorrectionList") and "retract" in str(result.get("commentCorrectionList")).lower() else None,
        open_access=compact(
            is_oa=result.get("isOpenAccess") == "Y",
            url=f"https://europepmc.org/articles/{pmcid}" if pmcid else None,
        ),
        url=f"https://europepmc.org/article/{result.get('source', 'MED')}/{result.get('id')}",
    )


def search(query: str, limit: int = 10, sort: str | None = None) -> dict[str, Any]:
    params: dict[str, Any] = {
        "query": query,
        "format": "json",
        "resultType": "core",
        "pageSize": max(1, min(int(limit), 100)),
    }
    if sort:
        params["sort"] = {"cited": "CITED desc", "newest": "P_PDATE_D desc", "cited_by_count": "CITED desc"}.get(
            sort.lower(), sort
        )
    url = build_url(f"{BASE}/search", params)
    payload = get_json(url)
    items = payload.get("resultList", {}).get("result") or []
    results = [record(item) for item in items]
    return envelope(
        "europepmc",
        "search",
        query,
        results,
        total=int(payload.get("hitCount") or len(results)),
        endpoints=[url],
        docs=[DOCS],
    )


def _sections(node: ET.Element, depth: int = 0) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    if depth > 4:
        return out
    for section in node.findall("sec"):
        title = clean_text("".join(section.find("title").itertext())) if section.find("title") is not None else "Section"
        paragraphs = []
        for para in section.findall("p"):
            text = clean_text("".join(para.itertext()))
            if text:
                paragraphs.append(text)
        if paragraphs:
            out.append({"section": title or "Section", "text": "\n".join(paragraphs)})
        out.extend(_sections(section, depth + 1))
    return out


def fulltext(pmcid: str, max_chars: int = 20000) -> dict[str, Any]:
    identifier = pmcid.strip()
    if not identifier.upper().startswith("PMC"):
        identifier = f"PMC{identifier.lstrip('PMCpmc')}"
    identifier = identifier.upper()
    url = f"{BASE}/{identifier}/fullTextXML"
    try:
        xml_text = get_text(url)
        return _parse_fulltext(identifier, xml_text, url, max_chars)
    except (HTTPError, ET.ParseError) as exc:
        # Most PMC records have no licensed full text; EBI answers 500 rather
        # than 404. Degrade to the indexed abstract instead of failing.
        fallback = search(f"PMCID:{identifier}", limit=1)
        record_ = next(iter(fallback["results"]), {})
        missing = envelope(
            "europepmc",
            "fulltext",
            identifier,
            [record_] if record_ else [],
            total=1 if record_ else 0,
            endpoints=[url] + fallback["provenance"]["endpoints"],
            docs=[DOCS, JATS],
        )
        missing["note"] = (
            f"No open-access JATS full text at Europe PMC ({exc}); "
            "returning the indexed abstract instead."
        )
        return missing


def _parse_fulltext(identifier: str, xml_text: str, url: str, max_chars: int) -> dict[str, Any]:
    root = ET.fromstring(xml_text)
    meta = root.find("front/article-meta")
    title = None
    if meta is not None and meta.find("title-group/article-title") is not None:
        title = clean_text("".join(meta.find("title-group/article-title").itertext()))
    abstract_parts = []
    if meta is not None:
        for chunk in meta.findall("abstract//p"):
            text = clean_text("".join(chunk.itertext()))
            if text:
                abstract_parts.append(text)
    body = root.find("body")
    sections = _sections(body) if body is not None else []
    license_url = None
    permissions = root.find("front/article-meta/permissions")
    if permissions is not None:
        license_node = permissions.find("license")
        if license_node is not None:
            license_url = license_node.get("{http://www.w3.org/1999/xlink}href") or clean_text(
                "".join(license_node.itertext())
            )
    text_body = "\n\n".join(f"## {item['section']}\n{item['text']}" for item in sections)
    truncated = truncate(text_body, max_chars)
    return envelope(
        "europepmc",
        "fulltext",
        identifier,
        [
            compact(
                pmcid=identifier,
                title=title,
                abstract="\n\n".join(abstract_parts) or None,
                sections=sections and [item["section"] for item in sections],
                text=truncated,
                characters=len(text_body),
                license=license_url,
                url=f"https://europepmc.org/articles/{identifier}",
            )
        ],
        total=1,
        endpoints=[url],
        docs=[DOCS, JATS],
    )


def fulltext_by_doi(doi: str, max_chars: int = 20000) -> dict[str, Any]:
    result = search(f'DOI:"{doi}"', limit=1)
    for item in result["results"]:
        if item.get("pmcid"):
            return fulltext(item["pmcid"], max_chars=max_chars)
    empty = envelope("europepmc", "fulltext", doi, [], total=0, endpoints=[], docs=[DOCS])
    empty["note"] = "No open-access PMC full text found for this DOI."
    return empty
