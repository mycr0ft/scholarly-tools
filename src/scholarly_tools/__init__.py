"""scholarly-tools: agent-agnostic scholarly search, full text and model-hub tools.

One dependency-free core (`scholarly_tools`) with two adapters:
`scholarly_tools.mcp_server` (MCP stdio server) and `scholarly_tools.tau_extension`
(native tau-agent extension).
"""

from __future__ import annotations

from .api import (
    ALIASES,
    COMMAND_HELP,
    SOURCES,
    authors,
    bibtex,
    citation_match,
    citations,
    command,
    convert_ids,
    fulltext,
    get,
    help_text,
    hub_files,
    hub_info,
    hub_read,
    preprint,
    preprint_published,
    references,
    related,
    search,
    venues,
)
from ._envelope import SCHEMA
from ._util import clean_text, compact, normalize_doi, truncate, year_of

__version__ = "0.1.0"

__all__ = [
    "__version__",
    "SCHEMA",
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
    "compact",
    "clean_text",
    "normalize_doi",
    "truncate",
    "year_of",
]
