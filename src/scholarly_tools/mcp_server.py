"""MCP stdio server exposing scholarly-tools to any MCP client (hermes, tau, Claude, ...).

Hand-rolled JSON-RPC 2.0 over stdin/stdout: no SDK dependency, so `pip install
scholarly-tools` is enough. Logs go to stderr only; stdout stays protocol-clean.

    scholarly-tools serve            # MCP server on stdio (default)
    scholarly-tools list             # print the tool schemas
    scholarly-tools call search '{"query": "CRISPR", "limit": 3}'
"""

from __future__ import annotations

import argparse
import json
import sys
import traceback
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .api import (
    COMMAND_HELP,
    authors,
    bibtex,
    citation_match,
    citations,
    command,
    convert_ids,
    fulltext,
    get,
    hub_files,
    hub_info,
    hub_read,
    references,
    related,
    search,
    venues,
)

SERVER_NAME = "scholarly-tools"
PROTOCOL_VERSION = "2025-06-18"
SUPPORTED_PROTOCOLS = ("2025-06-18", "2025-03-26", "2024-11-05")

_LIMIT = {"type": "integer", "minimum": 1, "maximum": 100, "default": 10, "description": "Maximum records to return."}
_SOURCE = {
    "type": "string",
    "enum": ["openalex", "semanticscholar", "crossref", "arxiv", "pubmed", "europepmc", "biorxiv", "medrxiv"],
    "description": "Upstream index. openalex is the broadest default; pubmed/europepmc for biomedicine; arxiv for preprints.",
}

TOOLS: list[dict[str, Any]] = [
    {
        "name": "scholarly_search",
        "title": "Search the scholarly literature",
        "description": (
            "Search papers across OpenAlex, Semantic Scholar, Crossref, arXiv, PubMed, Europe PMC, "
            "bioRxiv and medRxiv. Returns normalised records (title, authors, year, venue, DOI, PMID/PMCID, "
            "abstract, citation counts, open-access link) plus a provenance block naming the endpoints used. "
            "Use for topic, author, venue or keyword searches when you need citable literature."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string", "description": "Keywords, boolean expression or quoted phrase."},
                "source": _SOURCE,
                "limit": _LIMIT,
                "sort": {"type": "string", "description": "relevance | cited | newest | oldest"},
                "open_access_only": {"type": "boolean", "default": False},
                "from_date": {"type": "string", "description": "YYYY-MM-DD lower bound on publication date."},
                "to_date": {"type": "string", "description": "YYYY-MM-DD upper bound on publication date."},
                "work_type": {"type": "string", "description": "OpenAlex/Crossref type, e.g. article, journal-article, preprint."},
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "handler": lambda a: search(
            a["query"],
            a.get("source", "openalex"),
            int(a.get("limit", 10)),
            a.get("sort"),
            open_access_only=bool(a.get("open_access_only", False)),
            from_date=a.get("from_date"),
            to_date=a.get("to_date"),
            work_type=a.get("work_type"),
        ),
        "mutating": False,
    },
    {
        "name": "scholarly_paper",
        "title": "Fetch one paper's metadata",
        "description": (
            "Resolve a single work from any identifier: DOI (10.1038/...), PMID (35486828), PMCID (PMC9046468), "
            "arXiv id (2401.00001) or OpenAlex work id (W2741809807). The identifier form picks the source; "
            "pass source to force one. Falls back to a sibling index and says so in fallbackNote."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "identifier": {"type": "string"},
                "source": {"type": "string", "description": "Optional: openalex | crossref | semanticscholar | pubmed | europepmc | arxiv | biorxiv | medrxiv."},
            },
            "required": ["identifier"],
            "additionalProperties": False,
        },
        "handler": lambda a: get(a["identifier"], a.get("source")),
        "mutating": False,
    },
    {
        "name": "scholarly_citations",
        "title": "Walk citations or references",
        "description": (
            "For one work, list either the papers that cite it (direction=citations) or the papers it cites "
            "(direction=references). Give a DOI or OpenAlex id; source=semanticscholar is also supported."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "identifier": {"type": "string"},
                "direction": {"type": "string", "enum": ["citations", "references"], "default": "citations"},
                "source": {"type": "string", "enum": ["openalex", "semanticscholar"], "default": "openalex"},
                "limit": _LIMIT,
                "sort": {"type": "string", "description": "citations only: cited | newest"},
            },
            "required": ["identifier"],
            "additionalProperties": False,
        },
        "handler": lambda a: (
            references(a["identifier"], int(a.get("limit", 10)), a.get("source", "openalex"))
            if a.get("direction", "citations") == "references"
            else citations(a["identifier"], int(a.get("limit", 10)), a.get("source", "openalex"), a.get("sort"))
        ),
        "mutating": False,
    },
    {
        "name": "scholarly_fulltext",
        "title": "Read open-access full text",
        "description": (
            "Return sectioned full text for an open-access article from Europe PMC (JATS XML), given a PMCID, "
            "DOI or PMID. Output is grouped by section heading and truncated to max_chars."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "identifier": {"type": "string", "description": "PMCID, DOI or PMID."},
                "max_chars": {"type": "integer", "minimum": 500, "maximum": 200000, "default": 20000},
            },
            "required": ["identifier"],
            "additionalProperties": False,
        },
        "handler": lambda a: fulltext(a["identifier"], int(a.get("max_chars", 20000))),
        "mutating": False,
    },
    {
        "name": "scholarly_bibtex",
        "title": "Get BibTeX for a DOI",
        "description": "Fetch Crossref's BibTeX entry for a DOI, ready to paste into a .bib file.",
        "inputSchema": {
            "type": "object",
            "properties": {"doi": {"type": "string"}},
            "required": ["doi"],
            "additionalProperties": False,
        },
        "handler": lambda a: bibtex(a["doi"]),
        "mutating": False,
    },
    {
        "name": "scholarly_people",
        "title": "Find authors or venues",
        "description": "Search OpenAlex author profiles (ORCID, works count, affiliations) or venue/source records.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {"type": "string"},
                "kind": {"type": "string", "enum": ["author", "venue"], "default": "author"},
                "limit": _LIMIT,
            },
            "required": ["query"],
            "additionalProperties": False,
        },
        "handler": lambda a: (
            venues(a["query"], int(a.get("limit", 10)))
            if a.get("kind", "author") == "venue"
            else authors(a["query"], int(a.get("limit", 10)))
        ),
        "mutating": False,
    },
    {
        "name": "scholarly_ids",
        "title": "Convert or match article identifiers",
        "description": (
            "Convert between PMID, PMCID and DOI (NCBI ID Converter), find PubMed 'similar articles' for a PMID "
            "(link_kind=related), or match a bare citation string to a PMID (link_kind=citation with journal/year/"
            "volume/first_page/author)."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "ids": {"type": "string", "description": "Comma-separated identifiers, or a citation when link_kind=citation."},
                "id_type": {"type": "string", "default": "pmid", "description": "pmid | pmcid | doi"},
                "link_kind": {"type": "string", "enum": ["convert", "related", "citation"], "default": "convert"},
                "journal": {"type": "string"},
                "year": {"type": "string"},
                "volume": {"type": "string"},
                "first_page": {"type": "string"},
                "author": {"type": "string"},
            },
            "required": ["ids"],
            "additionalProperties": False,
        },
        "handler": lambda a: (
            related(a["ids"], int(a.get("limit", 10)))
            if a.get("link_kind") == "related"
            else citation_match(
                a.get("journal", a["ids"]),
                a.get("year", ""),
                a.get("volume", ""),
                a.get("first_page", ""),
                a.get("author", ""),
            )
            if a.get("link_kind") == "citation"
            else convert_ids(a["ids"], a.get("id_type", "pmid"))
        ),
        "mutating": False,
    },
    {
        "name": "scholarly_command",
        "title": "One-shot scholarly command line",
        "description": (
            "Compact command DSL for power users, e.g. 'openalex: CRISPR year_from=2024 open_access_only=true', "
            "'pmid:35486828', 'openalex_citations:W2741809807 limit=20', 'fulltext:PMC9046468', "
            "'bibtex:10.1038/s41586-020-2649-2', 'hf:meta-llama/Llama-3-8B'. Use when you already know the form; "
            "otherwise prefer the typed tools.\n\n" + COMMAND_HELP
        ),
        "inputSchema": {
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        "handler": lambda a: command(a["text"]),
        "mutating": False,
    },
    {
        "name": "hub_repo_info",
        "title": "Hugging Face repo info",
        "description": "Metadata for a Hugging Face model, dataset or space: task, library, downloads, likes, license, tags, file list, model card head.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_id": {"type": "string", "description": "e.g. meta-llama/Llama-3-8B"},
                "repo_type": {"type": "string", "enum": ["model", "dataset", "space"], "default": "model"},
            },
            "required": ["repo_id"],
            "additionalProperties": False,
        },
        "handler": lambda a: hub_info(a["repo_id"], a.get("repo_type", "model")),
        "mutating": False,
    },
    {
        "name": "hub_repo_files",
        "title": "List or read Hugging Face files",
        "description": "List a repo's files (with sizes) or read one text file (config.json, README.md, tokenizer_config.json, ...).",
        "inputSchema": {
            "type": "object",
            "properties": {
                "repo_id": {"type": "string"},
                "repo_type": {"type": "string", "enum": ["model", "dataset", "space"], "default": "model"},
                "path": {"type": "string", "description": "Sub-directory to list, or file path to read. Omit to list the root."},
                "recursive": {"type": "boolean", "default": False},
                "max_chars": {"type": "integer", "default": 20000},
            },
            "required": ["repo_id"],
            "additionalProperties": False,
        },
        "handler": lambda a: (
            hub_read(a["repo_id"], a["path"], a.get("repo_type", "model"), int(a.get("max_chars", 20000)))
            if a.get("path") and "." in a["path"].rsplit("/", 1)[-1]
            else hub_files(a["repo_id"], a.get("repo_type", "model"), a.get("path", ""), bool(a.get("recursive", False)))
        ),
        "mutating": False,
    },
]

_HANDLERS: dict[str, Callable[[dict[str, Any]], Any]] = {tool["name"]: tool["handler"] for tool in TOOLS}


def public_tools() -> list[dict[str, Any]]:
    """Tool descriptors without the local handler callables."""
    return [{key: value for key, value in tool.items() if key != "handler"} for tool in TOOLS]


def _ok(payload: Any) -> dict[str, Any]:
    text = json.dumps(payload, ensure_ascii=False, indent=2)
    result: dict[str, Any] = {"content": [{"type": "text", "text": text}], "isError": False}
    if isinstance(payload, dict):
        result["structuredContent"] = payload
    return result


def _err(message: str) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": message}], "isError": True}


def call_tool(name: str, arguments: dict[str, Any] | None) -> dict[str, Any]:
    handler = _HANDLERS.get(name)
    if handler is None:
        return _err(f"unknown tool {name!r}; available: {', '.join(_HANDLERS)}")
    try:
        return _ok(handler(arguments or {}))
    except KeyError as exc:
        return _err(f"missing required argument {exc}")
    except Exception as exc:  # surface the failure to the model, not the transport
        traceback.print_exc(file=sys.stderr)
        return _err(f"{type(exc).__name__}: {exc}")


def _handle(request: dict[str, Any]) -> dict[str, Any] | None:
    method = request.get("method")
    params = request.get("params") or {}
    request_id = request.get("id")
    if request_id is None:  # notification: no response
        return None
    if method == "initialize":
        requested = params.get("protocolVersion")
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "protocolVersion": requested if requested in SUPPORTED_PROTOCOLS else PROTOCOL_VERSION,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": __version__},
                "instructions": (
                    "Scholarly literature and model-hub tools. Start with scholarly_search, resolve records with "
                    "scholarly_paper, then scholarly_fulltext / scholarly_citations as needed."
                ),
            },
        }
    if method == "ping":
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"tools": public_tools()}}
    if method == "tools/call":
        payload = call_tool(params.get("name", ""), params.get("arguments"))
        return {"jsonrpc": "2.0", "id": request_id, "result": payload}
    if method in ("resources/list", "resourceTemplates/list"):
        return {"jsonrpc": "2.0", "id": request_id, "result": {"resources": []}}
    if method == "prompts/list":
        return {"jsonrpc": "2.0", "id": request_id, "result": {"prompts": []}}
    if method in ("logging/setLevel", "notifications/initialized"):
        return {"jsonrpc": "2.0", "id": request_id, "result": {}}
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "error": {"code": -32601, "message": f"method not found: {method}"},
    }


def _as_text(chunk: Any) -> str:
    """Accept both text and binary streams."""
    if isinstance(chunk, (bytes, bytearray)):
        return chunk.decode("utf-8", "replace")
    return chunk


def _messages(stream: Any):
    """Yield JSON-RPC objects from newline-delimited or Content-Length framed input."""
    while True:
        line = stream.readline()
        if not line:
            return
        stripped = _as_text(line).strip()
        if not stripped:
            continue
        if stripped.lower().startswith("content-length:"):
            try:
                length = int(stripped.split(":", 1)[1])
            except (IndexError, ValueError):
                continue
            while True:
                header = _as_text(stream.readline())
                if header in ("\r\n", "\n", ""):
                    break
            body = _as_text(stream.read(length))
            try:
                yield json.loads(body)
            except json.JSONDecodeError:
                continue
        else:
            try:
                yield json.loads(stripped)
            except json.JSONDecodeError:
                continue


def serve(stdin: Any = None, stdout: Any = None) -> int:
    instream = stdin or sys.stdin.buffer
    outstream = stdout or sys.stdout

    def _send(message: dict[str, Any]) -> None:
        payload = json.dumps(message, ensure_ascii=False) + "\n"
        try:
            outstream.write(payload)
        except TypeError:  # binary stream
            outstream.write(payload.encode("utf-8"))
        outstream.flush()

    for request in _messages(instream):
        if not isinstance(request, dict):
            continue
        try:
            response = _handle(request)
        except Exception as exc:  # never die mid-session
            traceback.print_exc(file=sys.stderr)
            if request.get("id") is not None:
                _send(
                    {
                        "jsonrpc": "2.0",
                        "id": request.get("id"),
                        "error": {"code": -32603, "message": f"{type(exc).__name__}: {exc}"},
                    }
                )
            continue
        if response is not None:
            _send(response)
    return 0


_TAU_SHIM = '''\
"""scholarly-tools tau extension (generated by `scholarly-tools install-tau`).

tau imports this module and calls ``setup(tau)``. It only puts the scholarly_tools
sources on sys.path and delegates to the real extension module, so keep this file
in sync by re-running the installer after moving the checkout.
"""

import pathlib
import sys

SRC = pathlib.Path(r"{src}")
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from scholarly_tools.tau_extension import setup  # noqa: E402,F401
'''


def _install_tau(target: str | None = None) -> int:
    """Write the tau extension shim into a tau extensions directory."""
    destination = (
        Path(target).expanduser()
        if target
        else Path.home() / ".tau" / "extensions"
    )
    if destination.suffix == ".py":
        path = destination
    else:
        path = destination / "scholarly_tools.py"
    src = Path(__file__).resolve().parents[1]
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_TAU_SHIM.format(src=src), encoding="utf-8")
    print(path)
    print(f"scholarly_tools sources: {src}")
    print("tau picks this up on its next start (or /reload).")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog=SERVER_NAME,
        description=__doc__,
        epilog=(
            "examples:\n"
            "  scholarly-tools list\n"
            "  scholarly-tools call scholarly_search '{\"query\": \"CRISPR\", \"limit\": 3}'\n"
            "  scholarly-tools serve            # MCP stdio server (what agents launch)"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--version", action="version", version=f"{SERVER_NAME} {__version__}")
    sub = parser.add_subparsers(dest="cmd")
    sub.add_parser("serve", help="run the MCP stdio server (explicit form of the default)")
    sub.add_parser("list", help="print tool schemas as JSON")
    call = sub.add_parser("call", help="invoke one tool and print its JSON result")
    call.add_argument("tool")
    call.add_argument("arguments", nargs="?", default="{}")
    install_tau = sub.add_parser("install-tau", help="write the tau extension shim")
    install_tau.add_argument(
        "target",
        nargs="?",
        default=None,
        help="tau extensions directory or .py path (default: ~/.tau/extensions)",
    )
    args = parser.parse_args(argv)

    if args.cmd is None:
        # No subcommand in an interactive shell: show how to use it instead of
        # blocking on stdin pretending to be a server.
        parser.print_help()
        return 0
    if args.cmd == "install-tau":
        return _install_tau(args.target)

    if args.cmd == "list":
        print(json.dumps(public_tools(), indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "call":
        try:
            payload = json.loads(args.arguments)
        except json.JSONDecodeError as exc:
            print(f"arguments must be JSON: {exc}", file=sys.stderr)
            return 2
        result = call_tool(args.tool, payload)
        text = result["content"][0]["text"]
        print(text)
        return 1 if result["isError"] else 0
    return serve()


if __name__ == "__main__":
    raise SystemExit(main())
