"""PubMed via NCBI E-utilities: search, metadata, ID conversion, related, citation match."""

from __future__ import annotations

import os
import urllib.parse
import xml.etree.ElementTree as ET
from typing import Any

from .._envelope import envelope
from .._http import RateLimiter, build_url, get_json, get_text
from .._util import clean_text, compact, year_of

BASE = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils"
IDCONV_URL = "https://pmc.ncbi.nlm.nih.gov/tools/idconv/api/v1/articles/"
DOCS = "https://www.ncbi.nlm.nih.gov/books/NBK25499/"
IDCONV_DOCS = "https://pmc.ncbi.nlm.nih.gov/tools/id-converter-api/"
TOOL_NAME = "scholarly-tools"
SORT = {"relevance": "relevance", "newest": "pub_date", "pub_date": "pub_date", "journal": "journal"}


def _api_key() -> str:
    return os.environ.get("NCBI_API_KEY", "").strip()


def _params(extra: dict[str, Any]) -> dict[str, Any]:
    params = {"db": "pubmed", "tool": TOOL_NAME, **extra}
    email = os.environ.get("NCBI_EMAIL", "").strip() or os.environ.get("SCHOLARLY_MAILTO", "").strip()
    if email:
        params["email"] = email
    if _api_key():
        params["api_key"] = _api_key()
    return params


def _limiter() -> RateLimiter:
    return RateLimiter(0.11 if _api_key() else 0.34)


_LIMITER = RateLimiter(0.34) if not _api_key() else RateLimiter(0.11)


def _text(node: ET.Element | None) -> str | None:
    return clean_text("".join(node.itertext())) if node is not None else None


def _scrub(url: str) -> str:
    if "api_key=" not in url:
        return url
    parts = urllib.parse.urlsplit(url)
    query = [(k, "[redacted]" if k == "api_key" else v) for k, v in urllib.parse.parse_qsl(parts.query)]
    return urllib.parse.urlunsplit(parts._replace(query=urllib.parse.urlencode(query)))


def _authors(article: ET.Element) -> list[str]:
    names = []
    for author in article.findall("AuthorList/Author"):
        last, given = _text(author.find("LastName")), _text(author.find("ForeName"))
        collective = _text(author.find("CollectiveName"))
        if collective:
            names.append(collective)
        elif last and given:
            names.append(f"{last} {given}")
        elif last:
            names.append(last)
    return names[:12]


def _pubdate(article: ET.Element) -> tuple[str | None, int | None]:
    issue = article.find("Journal/JournalIssue")
    node = issue.find("PubDate") if issue is not None else None
    if node is None:
        return None, None
    year = _text(node.find("Year"))
    month = _text(node.find("Month"))
    day = _text(node.find("Day"))
    medline = _text(node.find("MedlineDate"))
    if year:
        date = "-".join(part for part in (year, month, day) if part)
        return date, year_of(year)
    return medline, year_of(medline)


def _record_from_summary(item: dict[str, Any]) -> dict[str, Any]:
    ids = {entry.get("idtype"): entry.get("value") for entry in item.get("articleids") or [] if isinstance(entry, dict)}
    pubtypes = item.get("pubtype") or []
    return compact(
        source="pubmed",
        id=item.get("uid"),
        pmid=item.get("uid"),
        doi=ids.get("doi"),
        pmcid=ids.get("pmc"),
        title=clean_text(item.get("title")),
        year=year_of(item.get("pubdate"), item.get("epubdate")),
        date=clean_text(item.get("epubdate") or item.get("pubdate")),
        authors=[entry.get("name") for entry in item.get("authors") or [] if isinstance(entry, dict)][:12],
        venue=clean_text(item.get("fulljournalname") or item.get("source")),
        volume=item.get("volume"),
        issue=item.get("issue"),
        pages=item.get("pages"),
        type=pubtypes[0] if pubtypes else None,
        is_retracted=("Retracted Publication" in pubtypes) or None,
        url=f"https://pubmed.ncbi.nlm.nih.gov/{item.get('uid')}/",
    )


def _record_from_xml(node: ET.Element) -> dict[str, Any]:
    citation = node.find("MedlineCitation")
    article = citation.find("Article") if citation is not None else None
    if citation is None or article is None:
        return {}
    pmid = _text(citation.find("PMID"))
    ids = {}
    for aid in node.findall("PubmedData/ArticleIdList/ArticleId"):
        key = aid.get("IdType")
        if key:
            ids[key] = _text(aid)
    abstract_parts = []
    for chunk in article.findall("Abstract/AbstractText"):
        label, body = chunk.get("Label"), _text(chunk)
        if body:
            abstract_parts.append(f"{label}: {body}" if label else body)
    pubtypes = [_text(node_) for node_ in article.findall("PublicationTypeList/PublicationType")]
    date, year = _pubdate(article)
    journal = article.find("Journal")
    doi, pmcid = ids.get("doi"), ids.get("pmc")
    return compact(
        source="pubmed",
        id=pmid,
        pmid=pmid,
        doi=doi,
        pmcid=pmcid,
        title=_text(article.find("ArticleTitle")),
        abstract="\n".join(abstract_parts) or None,
        year=year,
        date=date,
        authors=_authors(article),
        venue=_text(journal.find("Title")) if journal is not None else None,
        volume=_text(journal.find("JournalIssue/Volume")) if journal is not None else None,
        issue=_text(journal.find("JournalIssue/Issue")) if journal is not None else None,
        pages=_text(article.find("Pagination/MedlinePgn")),
        type=pubtypes[0] if pubtypes else None,
        is_retracted=(
            "Retracted Publication" in pubtypes
            or "Retraction of Publication" in pubtypes
        )
        or None,
        url=f"https://pubmed.ncbi.nlm.nih.gov/{pmid}/",
        open_access=compact(
            is_oa=bool(pmcid),
            url=f"https://pmc.ncbi.nlm.nih.gov/articles/{pmcid}/" if pmcid else None,
        ),
    )


def search(
    query: str,
    limit: int = 10,
    sort: str | None = None,
    *,
    from_date: str | None = None,
    to_date: str | None = None,
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "term": query,
        "retmax": max(1, min(int(limit), 100)),
        "retmode": "json",
        "sort": SORT.get((sort or "relevance").lower(), sort or "relevance"),
    }
    if from_date or to_date:
        params.update({"datetype": "pdat", "mindate": from_date or "1900", "maxdate": to_date or "3000"})
    esearch_url = build_url(f"{BASE}/esearch.fcgi", _params(params))
    _LIMITER.wait()
    search_payload = get_json(esearch_url).get("esearchresult") or {}
    pmids = search_payload.get("idlist") or []
    if not pmids:
        return envelope("pubmed", "search", query, [], total=0, endpoints=[_scrub(esearch_url)], docs=[DOCS])
    summary_url = build_url(f"{BASE}/esummary.fcgi", _params({"id": ",".join(pmids), "retmode": "json"}))
    _LIMITER.wait()
    summary_payload = get_json(summary_url).get("result") or {}
    results = [_record_from_summary(summary_payload[pmid]) for pmid in pmids if pmid in summary_payload]
    return envelope(
        "pubmed",
        "search",
        query,
        results,
        total=int(search_payload.get("count") or len(pmids)),
        endpoints=[_scrub(esearch_url), _scrub(summary_url)],
        docs=[DOCS],
    )


def get(pmids: str | list[str]) -> dict[str, Any]:
    ids = pmids if isinstance(pmids, list) else [item for item in str(pmids).replace(",", " ").split() if item]
    if not ids:
        raise ValueError("no PubMed IDs given")
    url = build_url(f"{BASE}/efetch.fcgi", _params({"id": ",".join(ids[:50]), "retmode": "xml"}))
    _LIMITER.wait()
    root = ET.fromstring(get_text(url))
    results = [_record_from_xml(node) for node in root.findall("PubmedArticle")]
    return envelope("pubmed", "get", ",".join(ids), results, total=len(results), endpoints=[_scrub(url)], docs=[DOCS])


def convert(ids: str | list[str], id_type: str = "pmid") -> dict[str, Any]:
    values = ids if isinstance(ids, list) else [item for item in str(ids).replace(",", " ").split() if item]
    params = {"ids": ",".join(values[:50]), "format": "json"}
    if id_type:
        params["idtype"] = id_type
    email = os.environ.get("NCBI_EMAIL", "").strip() or os.environ.get("SCHOLARLY_MAILTO", "").strip()
    if email:
        params["email"] = email
    if _api_key():
        params["tool"] = TOOL_NAME
    url = build_url(IDCONV_URL, params)
    payload = get_json(url)
    results = [
        compact(
            requested_id=item.get("requested-id"),
            pmid=item.get("pmid"),
            pmcid=item.get("pmcid"),
            doi=item.get("doi"),
            error=item.get("errmsg"),
            url=f"https://pubmed.ncbi.nlm.nih.gov/{item.get('pmid')}/" if item.get("pmid") else None,
        )
        for item in payload.get("records") or []
    ]
    return envelope("pubmed", "convert", ",".join(values), results, total=len(results), endpoints=[url], docs=[IDCONV_DOCS, DOCS])


def related(pmids: str | list[str], limit: int = 10) -> dict[str, Any]:
    ids = pmids if isinstance(pmids, list) else [item for item in str(pmids).replace(",", " ").split() if item]
    url = build_url(
        f"{BASE}/elink.fcgi",
        _params({"dbfrom": "pubmed", "cmd": "neighbor", "linkname": "pubmed_pubmed", "id": ",".join(ids[:20]), "retmode": "json"}),
    )
    _LIMITER.wait()
    payload = get_json(url)
    links: list[str] = []
    for linkset in (payload.get("linksets") or []):
        for linksetdb in linkset.get("linksetdbs") or []:
            if linksetdb.get("linkname") == "pubmed_pubmed":
                links.extend(str(item) for item in linksetdb.get("links") or [])
    wanted = [pmid for pmid in links if pmid not in set(ids)][: max(1, int(limit))]
    if not wanted:
        return envelope("pubmed", "related", ",".join(ids), [], total=0, endpoints=[_scrub(url)], docs=[DOCS])
    result = get(wanted)
    result["mode"] = "related"
    result["query"] = ",".join(ids)
    result["provenance"]["endpoints"].insert(0, _scrub(url))
    return result


def citation_match(
    journal: str,
    year: str | int,
    volume: str = "",
    first_page: str = "",
    author: str = "",
    key: str = "ref",
) -> dict[str, Any]:
    bdata = f"{journal}|{year}|{volume}|{first_page}|{author}|{key}|"
    url = build_url(f"{BASE}/ecitmatch.cgi", {"db": "pubmed", "retmode": "xml", "bdata": bdata})
    _LIMITER.wait()
    text = get_text(url)
    results = []
    for line in text.splitlines():
        parts = line.strip().split("|")
        if len(parts) >= 8:
            results.append(
                compact(
                    journal=parts[0],
                    year=parts[1],
                    volume=parts[2],
                    first_page=parts[3],
                    author=parts[4],
                    key=parts[5],
                    pmid=parts[6] or None,
                    status=parts[7],
                    url=f"https://pubmed.ncbi.nlm.nih.gov/{parts[6]}/" if parts[6] else None,
                )
            )
    return envelope("pubmed", "citation-match", bdata, results, total=len(results), endpoints=[url], docs=[DOCS])
