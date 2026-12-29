"""Public API: source dispatch, identifier auto-detection, fallbacks, command DSL."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from typing import Any, Callable

from . import hub
from ._envelope import envelope
from ._http import HTTPError
from .sources import arxiv_, crossref, europepmc, openalex, preprints, pubmed, semanticscholar

SOURCES = (
    "openalex",
    "semanticscholar",
    "crossref",
    "arxiv",
    "pubmed",
    "europepmc",
    "biorxiv",
    "medrxiv",
)
ALIASES = {
    "s2": "semanticscholar",
    "semantic": "semanticscholar",
    "semanticscholar": "semanticscholar",
    "oa": "openalex",
    "pm": "pubmed",
    "pmc": "europepmc",
    "epmc": "europepmc",
    "rxiv": "biorxiv",
}
_FALLBACK_ERRORS = (HTTPError, ET.ParseError, ValueError)

_DOI_RE = re.compile(r"^(?:doi:\s*)?(10\.\d{4,9}/\S+)$", re.IGNORECASE)
_PMID_RE = re.compile(r"^(?:pmid:\s*)?(\d{6,9})$", re.IGNORECASE)
_PMCID_RE = re.compile(r"^pmcid:\s*(PMC\d+)$|^(PMC\d+)$", re.IGNORECASE)
_ARXIV_RE = re.compile(r"^(?:arxiv:\s*)?(\d{4}\.\d{4,5})(v\d+)?$", re.IGNORECASE)
_OPENALEX_RE = re.compile(r"^(?:openalex:\s*)?(?:https?://openalex\.org/)?(W\d+)$", re.IGNORECASE)
_OPTION_RE = re.compile(r"""(?:^|\s)([a-zA-Z_][\w-]*)=(?:"([^"]*)"|'([^']*)'|([^\s;]+))""")


def _canonical(source: str) -> str:
    key = (source or "openalex").strip().lower()
    key = ALIASES.get(key, key)
    if key not in SOURCES:
        raise ValueError(f"unknown source {source!r}; choose from {', '.join(SOURCES)}")
    return key


def _fallback(primary: Callable[[], dict], pname: str, secondary: Callable[[], dict], sname: str) -> dict:
    try:
        return primary()
    except _FALLBACK_ERRORS as exc:
        payload = secondary()
        payload["fallbackFrom"] = pname
        payload["fallbackNote"] = f"{pname} was unavailable ({exc}); these records come from {sname}."
        return payload


def search(
    query: str,
    source: str = "openalex",
    limit: int = 10,
    sort: str | None = None,
    *,
    open_access_only: bool = False,
    from_date: str | None = None,
    to_date: str | None = None,
    work_type: str | None = None,
) -> dict[str, Any]:
    """Search one source. Falls back to a sibling index when a source fails."""
    key = _canonical(source)
    limit = max(1, int(limit))
    if key == "openalex":
        return openalex.search(
            query,
            limit,
            sort,
            open_access_only=open_access_only,
            from_date=from_date,
            to_date=to_date,
            work_type=work_type,
        )
    if key == "semanticscholar":
        year = f"{from_date[:4]}-{to_date[:4]}" if from_date and to_date else None
        return _fallback(
            lambda: semanticscholar.search(query, limit, sort, year=year),
            "semanticscholar",
            lambda: openalex.search(query, limit, sort, open_access_only=open_access_only),
            "openalex",
        )
    if key == "crossref":
        return crossref.search(query, limit, from_date=from_date, to_date=to_date, work_type=work_type)
    if key == "arxiv":
        return arxiv_.search(query, limit, sort)
    if key == "pubmed":
        return pubmed.search(query, limit, sort, from_date=from_date, to_date=to_date)
    if key == "europepmc":
        return europepmc.search(query, limit, sort)
    # biorxiv / medrxiv expose no keyword search: use Europe PMC's preprint index.
    if ".." in query and re.fullmatch(r"\s*\d{4}-\d{2}-\d{2}\.\.\d{4}-\d{2}-\d{2}\s*", query):
        start, end = (part.strip() for part in query.split(".."))
        return preprints.listing(key, start, end, limit)
    payload = europepmc.search(f"({query}) AND SRC:PPR", limit, sort)
    payload["note"] = f"{key} has no keyword search API; these preprint records come from Europe PMC (SRC:PPR)."
    return payload


def get(identifier: str, source: str | None = None) -> dict[str, Any]:
    """Look up one record. The identifier form picks the source unless given."""
    text = (identifier or "").strip()
    key = _canonical(source) if source else None
    if key is None:
        if _OPENALEX_RE.match(text):
            key = "openalex"
        elif _DOI_RE.match(text):
            key = "crossref"
        elif _PMCID_RE.match(text):
            key = "europepmc"
        elif _PMID_RE.match(text):
            key = "pubmed"
        elif _ARXIV_RE.match(text):
            key = "arxiv"
        else:
            raise ValueError(
                "unrecognised identifier; give a DOI (10.xxxx/...), PMID, PMCID (PMC...), "
                "arXiv id (2401.00001) or OpenAlex work id (W...), or pass source= explicitly"
            )
    if key == "openalex":
        return openalex.get_work(text)
    if key == "crossref":
        doi = _DOI_RE.match(text)
        clean = doi.group(1) if doi else text
        return _fallback(
            lambda: crossref.get(clean),
            "crossref",
            lambda: openalex.get_work(f"doi:{clean}"),
            "openalex",
        )
    if key == "pubmed":
        ids = _PMID_RE.match(text)
        return pubmed.get(ids.group(1) if ids else text)
    if key == "europepmc":
        match = _PMCID_RE.match(text)
        pmcid = (match.group(1) or match.group(2)) if match else text
        payload = europepmc.fulltext(pmcid, max_chars=2000)
        return payload
    if key == "arxiv":
        match = _ARXIV_RE.match(text)
        ident = match.group(0) if match else text
        return _fallback(
            lambda: arxiv_.get(ident),
            "arxiv",
            lambda: semanticscholar.get(f"arxiv:{match.group(1) if match else text}"),
            "semanticscholar",
        )
    if key == "semanticscholar":
        return semanticscholar.get(text)
    if key in ("biorxiv", "medrxiv"):
        return preprints.get(text, key)
    raise ValueError(f"source {source!r} cannot resolve records")


def citations(identifier: str, limit: int = 10, source: str | None = None, sort: str | None = None) -> dict[str, Any]:
    """Works that cite this one, newest/most-cited first."""
    key = _canonical(source or ("openalex" if not _DOI_RE.match(identifier) else "openalex"))
    if key == "semanticscholar":
        return semanticscholar.citations(identifier, limit)
    return openalex.citations(identifier, limit, sort)


def references(identifier: str, limit: int = 25, source: str | None = None) -> dict[str, Any]:
    """Works this one cites."""
    key = _canonical(source or "openalex")
    if key == "semanticscholar":
        return semanticscholar.references(identifier, limit)
    return openalex.references(identifier, limit)


def fulltext(identifier: str, max_chars: int = 20000) -> dict[str, Any]:
    """Open-access full text (PMC/JATS) for a PMCID, DOI or PMID."""
    text = (identifier or "").strip()
    pmcid = _PMCID_RE.match(text)
    if pmcid:
        return europepmc.fulltext(pmcid.group(1) or pmcid.group(2), max_chars=max_chars)
    doi = _DOI_RE.match(text)
    if doi:
        return europepmc.fulltext_by_doi(doi.group(1), max_chars=max_chars)
    pmid = _PMID_RE.match(text)
    if pmid:
        converted = pubmed.convert(pmid.group(1), "pmid")
        for item in converted.get("results") or []:
            if item.get("pmcid"):
                return europepmc.fulltext(item["pmcid"], max_chars=max_chars)
        payload = envelope("europepmc", "fulltext", text, [], total=0, docs=[europepmc.DOCS])
        payload["note"] = "That PMID has no open-access PMC full text."
        return payload
    if text.lower().startswith("pmc"):
        return europepmc.fulltext(text, max_chars=max_chars)
    raise ValueError("full text needs a PMCID, DOI or PMID")


def bibtex(doi: str) -> dict[str, Any]:
    return crossref.bibtex(doi)


def authors(query: str, limit: int = 10) -> dict[str, Any]:
    return openalex.search_authors(query, limit)


def venues(query: str, limit: int = 10) -> dict[str, Any]:
    return openalex.search_venues(query, limit)


def preprint(doi: str, server: str = "biorxiv") -> dict[str, Any]:
    return preprints.get(doi, server)


def preprint_published(doi: str, server: str = "biorxiv") -> dict[str, Any]:
    return preprints.published_links(doi, server)


def citation_match(journal: str, year: str | int, volume: str = "", first_page: str = "", author: str = "") -> dict[str, Any]:
    return pubmed.citation_match(journal, year, volume, first_page, author)


def convert_ids(ids: str, id_type: str = "pmid") -> dict[str, Any]:
    return pubmed.convert(ids, id_type)


def related(pmids: str, limit: int = 10) -> dict[str, Any]:
    return pubmed.related(pmids, limit)


def hub_info(repo_id: str, repo_type: str = "model") -> dict[str, Any]:
    return hub.info(repo_id, repo_type)


def hub_files(repo_id: str, repo_type: str = "model", path: str = "", recursive: bool = False) -> dict[str, Any]:
    return hub.files(repo_id, repo_type, path, recursive)


def hub_read(repo_id: str, path: str, repo_type: str = "model", max_chars: int = 20000) -> dict[str, Any]:
    return hub.read_file(repo_id, path, repo_type, max_chars=max_chars)


def _int(options: dict[str, str], key: str, default: int) -> int:
    try:
        return int(options.get(key, default))
    except (TypeError, ValueError):
        return default


def _bool(options: dict[str, str], key: str) -> bool:
    return str(options.get(key, "")).strip().lower() in {"1", "true", "yes", "y", "on"}


def _split_options(text: str) -> tuple[str, dict[str, str]]:
    options: dict[str, str] = {}

    def _replace(match: re.Match[str]) -> str:
        value = match.group(2) or match.group(3) or match.group(4) or ""
        options[match.group(1).lower()] = value
        return " "

    return re.sub(_OPTION_RE, _replace, text).strip(), options


def _dates(options: dict[str, str]) -> tuple[str | None, str | None]:
    from_date = options.get("from_date") or options.get("from")
    to_date = options.get("to_date") or options.get("to")
    if options.get("year_from"):
        from_date = f"{options['year_from']}-01-01"
    if options.get("year_to"):
        to_date = f"{options['year_to']}-12-31"
    if options.get("year") and not from_date:
        year = options["year"]
        clean = re.match(r"\d{4}", year)
        if clean:
            from_date, to_date = f"{clean.group(0)}-01-01", f"{clean.group(0)}-12-31"
    return from_date, to_date


def command(text: str) -> dict[str, Any]:
    """Feynman-style single-entry command: `<verb>[:<arg>] key=value ...`."""
    raw = (text or "").strip()
    if not raw:
        raise ValueError("empty command")
    arg, options = _split_options(raw)
    from_date, to_date = _dates(options)
    limit = _int(options, "limit", 10)
    sort = options.get("sort")
    lower = arg.lower()

    prefixed = re.match(r"^([a-z][a-z0-9_-]*)\s*:\s*(.*)$", arg, re.IGNORECASE | re.DOTALL)
    verb, rest = (prefixed.group(1).lower(), prefixed.group(2).strip()) if prefixed else (lower, "")

    if verb in ("semantic", "semanticscholar", "s2") and rest:
        return search(rest, "semanticscholar", limit, sort, open_access_only=_bool(options, "open_access_only"))
    if verb in ("openalex", "openalex_search_works", "openalex_search") and rest:
        return search(rest, "openalex", limit, sort, open_access_only=_bool(options, "open_access_only"), from_date=from_date, to_date=to_date)
    if verb == "openalex_get_work" and rest:
        return openalex.get_work(rest)
    if verb == "openalex_citations" and rest:
        return openalex.citations(rest, limit, sort)
    if verb == "openalex_references" and rest:
        return openalex.references(rest, limit)
    if verb in ("openalex_search_authors", "openalex_authors") and rest:
        return authors(rest, limit)
    if verb in ("openalex_search_venues", "openalex_venues") and rest:
        return venues(rest, limit)
    if verb == "arxiv" and rest:
        return arxiv_.search(rest, limit, sort)
    if verb in ("arxiv_get_papers", "arxiv_ids") and rest:
        return arxiv_.get(rest, limit)
    if verb in ("pubmed_search", "ps") and rest:
        return search(rest, "pubmed", limit, sort, from_date=from_date, to_date=to_date)
    if verb in ("europepmc", "epmc") and rest:
        return europepmc.search(rest, limit, sort)
    if verb in ("crossref_search", "crossref") and rest:
        if _DOI_RE.match(rest):
            return crossref.get(rest)
        return search(rest, "crossref", limit, from_date=from_date, to_date=to_date)
    if verb in ("doi", "get") and rest:
        return get(rest)
    if verb == "bibtex" and rest:
        return bibtex(rest)
    if verb in ("pmid", "pubmed_get") and rest:
        return pubmed.get(rest)
    if verb in ("convert", "ids") and rest:
        return pubmed.convert(rest, options.get("id_type", "pmid"))
    if verb in ("related", "links") and rest:
        return pubmed.related(rest, limit)
    if verb in ("fulltext", "full-text", "pmc") and rest:
        return fulltext(rest, _int(options, "max_chars", 20000))
    if verb in ("biorxiv", "medrxiv") and rest:
        return preprints.get(rest, verb)
    if verb in ("citation", "citmatch"):
        return pubmed.citation_match(
            options.get("journal", rest),
            options.get("year", ""),
            options.get("volume", ""),
            options.get("first_page", options.get("page", "")),
            options.get("author", ""),
        )
    if verb in ("hf", "hf_model", "hf_repo") and rest:
        repo_type = options.get("repo_type", "model")
        return hub.info(rest, repo_type)
    if verb == "hf_files" and rest:
        return hub.files(rest, options.get("repo_type", "model"), options.get("path", ""), _bool(options, "recursive"))
    if verb == "hf_read" and rest:
        return hub.read_file(
            rest,
            options.get("path", ""),
            options.get("repo_type", "model"),
            max_chars=_int(options, "max_chars", 20000),
        )

    if _DOI_RE.match(arg):
        return get(arg)
    if _PMID_RE.match(arg):
        return pubmed.get(arg)
    if _PMCID_RE.match(arg):
        return fulltext(arg)
    if _ARXIV_RE.match(arg):
        return get(arg)
    if lower.startswith("help"):
        return envelope("scholarly-tools", "help", raw, [{"text": help_text()}])
    return search(arg, "openalex", limit, sort, open_access_only=_bool(options, "open_access_only"), from_date=from_date, to_date=to_date)


def help_text() -> str:
    return COMMAND_HELP


COMMAND_HELP = """\
Scholarly command forms (options are `key=value` after the payload):

search
  openalex: CRISPR off-target   limit=10 year_from=2024 open_access_only=true
  semantic: protein folding     limit=10 sort=cited
  crossref: graph neural nets   work_type=journal-article from=2020-01-01
  arxiv: diffusion models       limit=20 sort=newest
  pubmed: CAR-T persistence     limit=10 from=2023-01-01
  europepmc: mRNA vaccine       limit=10 sort=cited
  biorxiv: 2024-01-01..2024-01-31

records
  doi:10.1038/s41586-020-2649-2
  pmid:35486828            or just  35486828
  pmcid:PMC9046468
  arxiv:2401.00001         or  openalex_get_work:W2741809807

links and extras
  openalex_citations:W2741809807  limit=20
  openalex_references:W2741809807 limit=30
  related:35486828
  convert:35486828 id_type=pmid
  fulltext:PMC9046468 max_chars=12000
  bibtex:10.1038/s41586-020-2649-2
  citation journal=Nature year=2022 volume=604 first_page=123 author=Doudna

people and venues
  openalex_search_authors:Jennifer Doudna
  openalex_search_venues:Nature

model hubs
  hf:meta-llama/Llama-3-8B
  hf_files:meta-llama/Llama-3-8B repo_type=model
  hf_read:owner/repo path=README.md
"""


__all__ = [
    "SOURCES",
    "ALIASES",
    "search",
    "get",
    "citations",
    "references",
    "fulltext",
    "bibtex",
    "authors",
    "venues",
    "preprint",
    "preprint_published",
    "citation_match",
    "convert_ids",
    "related",
    "hub_info",
    "hub_files",
    "hub_read",
    "command",
    "help_text",
    "COMMAND_HELP",
]
