"""Offline tests: no network. Live API checks live in test_live.py (-m live)."""

from __future__ import annotations

import asyncio
import json
import sys
import types

import pytest

import scholarly_tools as st
import scholarly_tools.api as api
from scholarly_tools import _envelope, _util, mcp_server


# --- _util -----------------------------------------------------------------


def test_normalize_doi_strips_prefixes():
    assert _util.normalize_doi("https://doi.org/10.1038/S41586") == "10.1038/s41586"
    assert _util.normalize_doi("doi:10.1/AbC") == "10.1/abc"
    assert _util.normalize_doi("") is None
    assert _util.normalize_doi(None) is None


def test_year_of_takes_first_parseable_value():
    assert _util.year_of("2021-04-01", 1999) == 2021
    assert _util.year_of(None, "1999") == 1999
    assert _util.year_of("nope") is None


def test_abstract_from_inverted_index_reassembles_words():
    index = {"Base": [0], "editing": [1], "works": [2], "well": [3], ".": [4]}
    assert _util.abstract_from_inverted_index(index) == "Base editing works well ."
    assert _util.abstract_from_inverted_index({"Base": [0], "works": [1, 3], "well": [2]}) == "Base works well works"
    assert _util.abstract_from_inverted_index({}) is None


def test_truncate_and_clean_text():
    assert _util.truncate("abcdef", 3) == "abc [...]"
    assert _util.truncate("abc", 10) == "abc"
    assert _util.truncate(None, 3) is None
    assert _util.clean_text("<p>hi</p>\n\n x  ") == "hi x"
    assert _util.clean_text("   ") is None


def test_dedupe_and_first_and_as_list():
    assert _util.dedupe(["a", "b", "a"]) == ["a", "b"]
    assert _util.first([]) is None
    assert _util.first([0, 1], default=9) == 0
    assert _util.as_list(None) == []
    assert _util.as_list("x") == ["x"]


# --- envelope --------------------------------------------------------------


def test_envelope_shape_and_has_more():
    env = _envelope.envelope("openalex", "search", "q", [{"a": 1}], total=5, endpoints=["https://x"], docs=["https://d"])
    assert env["schema"] == "scholarly-tools/1"
    assert env["totalCount"] == 5 and env["returned"] == 1
    assert env["hasMore"] is True
    assert env["provenance"] == {"docs": ["https://d"], "endpoints": ["https://x"]}


def test_envelope_note_only_when_set():
    env = _envelope.envelope("pubmed", "search", "q", [])
    assert "note" not in env
    assert env["hasMore"] is False
    assert "note" in _envelope.envelope("pubmed", "search", "q", [], note="degraded")


# --- api routing (all sources stubbed) ------------------------------------


@pytest.fixture()
def stub(monkeypatch):
    calls = []

    def make(name, payload=None):
        def fn(*a, **kw):
            calls.append((name, a, kw))
            return payload if payload is not None else {"schema": "stub", "source": name}

        return fn

    for mod, fns in (
        (api.openalex, ("search", "get_work", "citations", "references", "search_authors", "search_venues")),
        (api.crossref, ("search", "get", "bibtex")),
        (api.pubmed, ("search", "get", "convert", "related", "citation_match")),
        (api.europepmc, ("search", "fulltext", "fulltext_by_doi")),
        (api.arxiv_, ("search", "get")),
        (api.semanticscholar, ("search", "get", "citations", "references")),
        (api.preprints, ("get", "listing", "published_links")),
        (api.hub, ("info", "files", "read_file")),
    ):
        for fn in fns:
            monkeypatch.setattr(mod, fn, make(f"{mod.__name__.split('.')[-1]}.{fn}"), raising=False)
    return calls


def test_get_picks_source_from_identifier(stub):
    api.get("10.1038/s41586-020-2649-2")
    api.get("35486828")
    api.get("PMC7029759")
    api.get("2309.08600")
    api.get("W2741809807")
    names = [name for name, _, _ in stub]
    assert names[0] == "crossref.get"
    assert "pubmed.get" in names
    assert "europepmc.fulltext" in names
    assert "arxiv_.get" in names
    assert names[-1] == "openalex.get_work"


def test_get_rejects_unrecognised_identifier(stub):
    with pytest.raises(ValueError):
        api.get("garbage")


def test_get_honours_explicit_source(stub):
    api.get("10.1101/2024.05.28.596311", "biorxiv")
    assert stub[-1][0] == "preprints.get"


def test_search_routes_and_aliases(stub):
    api.search("x", "s2")
    api.search("x", "oa")
    api.search("x", "pm")
    api.search("x", "pmc")
    got = [name for name, _, _ in stub]
    assert got[:4] == [
        "semanticscholar.search",
        "openalex.search",
        "pubmed.search",
        "europepmc.search",
    ]


def test_search_preprint_keyword_goes_through_europepmc(stub):
    payload = api.search("protein folding", "biorxiv")
    assert stub[-1][0] == "europepmc.search"
    assert "SRC:PPR" in stub[-1][1][0]
    assert "Europe PMC" in payload["note"]


def test_search_biorxiv_date_range_uses_listing(stub):
    api.search("2024-06-01..2024-06-02", "biorxiv", 5)
    assert stub[-1][0] == "preprints.listing"
    assert stub[-1][1] == ("biorxiv", "2024-06-01", "2024-06-02", 5)


def test_citations_and_references_default_to_openalex(stub):
    api.citations("W2741809807", 3)
    api.references("W2741809807", 3)
    assert [name for name, _, _ in stub] == ["openalex.citations", "openalex.references"]


def test_citations_switch_to_semanticscholar(stub):
    api.citations("10.1/x", 3, "s2")
    assert stub[-1][0] == "semanticscholar.citations"


def test_command_dsl_dispatch(stub):
    api.command("semantic: base editing year_from=2020 limit=3")
    assert stub[-1][0] == "semanticscholar.search"
    api.command("openalex_citations:W2741809807 limit=5")
    assert stub[-1][0] == "openalex.citations"
    api.command("pmid:35486828")
    assert stub[-1][0] == "pubmed.get"
    api.command("convert:35486828 id_type=pmid")
    assert stub[-1][0] == "pubmed.convert"
    api.command("fulltext:PMC7029759 max_chars=500")
    assert stub[-1][0] == "europepmc.fulltext"


def test_command_rejects_empty():
    with pytest.raises(ValueError):
        api.command("   ")


def test_command_quoted_options(stub):
    api.command('openalex: base editing open_access_only=true limit=2')
    _, args, kwargs = stub[-1]
    assert kwargs.get("open_access_only") is True
    assert args[1] == 2


# --- MCP transport ---------------------------------------------------------


def test_tool_table_is_consistent():
    names = [tool["name"] for tool in mcp_server.TOOLS]
    assert len(names) == len(set(names)) == 10
    for tool in mcp_server.TOOLS:
        assert tool["description"].strip()
        assert tool["inputSchema"]["type"] == "object"
        assert "handler" in tool


def test_public_tools_hides_handlers():
    assert all("handler" not in tool for tool in mcp_server.public_tools())


def _rpc(method, params=None, request_id=1):
    return mcp_server._handle({"jsonrpc": "2.0", "id": request_id, "method": method, "params": params or {}})


def test_initialize_negotiates_protocol():
    reply = _rpc("initialize", {"protocolVersion": "2025-03-26"})
    assert reply["result"]["protocolVersion"] == "2025-03-26"
    future = _rpc("initialize", {"protocolVersion": "1999-01-01"})
    assert future["result"]["protocolVersion"] == mcp_server.PROTOCOL_VERSION
    assert future["result"]["serverInfo"]["name"] == mcp_server.SERVER_NAME


def test_tools_list_matches_table():
    reply = _rpc("tools/list")
    assert [t["name"] for t in reply["result"]["tools"]] == [t["name"] for t in mcp_server.TOOLS]


def test_notification_gets_no_reply():
    assert mcp_server._handle({"jsonrpc": "2.0", "method": "notifications/initialized"}) is None


def test_unknown_tool_is_reported_as_error():
    result = mcp_server.call_tool("nope", {})
    assert result["isError"] is True
    assert "scholarly_search" in result["content"][0]["text"]


def test_handler_exception_becomes_error_payload(monkeypatch):
    monkeypatch.setitem(mcp_server._HANDLERS, "scholarly_search", lambda args: 1 / 0)
    result = mcp_server.call_tool("scholarly_search", {"query": "x"})
    assert result["isError"] is True
    assert "ZeroDivisionError" in result["content"][0]["text"]


def test_serve_round_trip_over_pipes(monkeypatch):
    monkeypatch.setitem(mcp_server._HANDLERS, "scholarly_search", lambda args: {"ok": args["query"]})
    import io

    lines = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "scholarly_search", "arguments": {"query": "crispr"}}},
    ]
    stdin = io.StringIO("".join(json.dumps(line) + "\n" for line in lines))
    stdout = io.StringIO()
    assert mcp_server.serve(stdin, stdout) == 0
    replies = [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]
    assert [r["id"] for r in replies] == [1, 2, 3]
    assert replies[0]["result"]["serverInfo"]["name"] == mcp_server.SERVER_NAME
    assert len(replies[1]["result"]["tools"]) == len(mcp_server.TOOLS)
    call = replies[2]["result"]
    assert call["isError"] is False
    assert json.loads(call["content"][0]["text"]) == {"ok": "crispr"}
    assert call["structuredContent"] == {"ok": "crispr"}


# --- tau adapter -----------------------------------------------------------


@pytest.fixture()
def fake_tau(monkeypatch):
    tau_agent = types.ModuleType("tau_agent")
    messages = types.ModuleType("tau_agent.messages")
    tools = types.ModuleType("tau_agent.tools")

    class TextContent:
        def __init__(self, text: str):
            self.text = text
            self.type = "text"

    class AgentToolResult:
        def __init__(self, content, details=None):
            self.content = content
            self.details = details

    class AgentTool:
        def __init__(self, **kwargs):
            self.__dict__.update(kwargs)

    messages.TextContent = TextContent
    tools.AgentToolResult = AgentToolResult
    tools.AgentTool = AgentTool
    tau_agent.messages = messages
    tau_agent.tools = tools
    monkeypatch.setitem(sys.modules, "tau_agent", tau_agent)
    monkeypatch.setitem(sys.modules, "tau_agent.messages", messages)
    monkeypatch.setitem(sys.modules, "tau_agent.tools", tools)

    class Tau:
        def __init__(self):
            self.tools = []

        def register_tool(self, tool):
            self.tools.append(tool)

    from scholarly_tools import tau_extension

    tau = Tau()
    tau_extension.setup(tau)
    assert len(tau.tools) == len(mcp_server.TOOLS)
    assert [t.name for t in tau.tools] == [t["name"] for t in mcp_server.TOOLS]
    return tau, tau_extension


def test_tau_setup_registers_every_tool(fake_tau):
    tau, _ = fake_tau
    first = tau.tools[0]
    assert first.parameters["type"] == "object"
    assert first.description.strip()
    assert isinstance(first.execute_fn, object)


def test_tau_executor_bridges_call_tool(fake_tau, monkeypatch):
    tau, tau_extension = fake_tau
    seen = {}

    def fake_call(name, arguments):
        seen["name"] = name
        seen["args"] = arguments
        return {"content": [{"type": "text", "text": "PAYLOAD"}], "isError": False, "structuredContent": {"k": 1}}

    monkeypatch.setattr(tau_extension, "call_tool", fake_call)
    tool = next(t for t in tau.tools if t.name == "scholarly_paper")
    result = asyncio.run(tool.execute_fn("call-1", {"identifier": "10.1/x"}))
    assert result.content[0].text == "PAYLOAD"
    assert result.details == {"k": 1}
    assert seen["name"] == "scholarly_paper"
    assert seen["args"] == {"identifier": "10.1/x"}


def test_tau_executor_prefixes_errors(fake_tau, monkeypatch):
    tau, tau_extension = fake_tau
    monkeypatch.setattr(
        tau_extension,
        "call_tool",
        lambda name, arguments: {"content": [{"type": "text", "text": "boom"}], "isError": True},
    )
    tool = tau.tools[0]
    result = asyncio.run(tool.execute_fn("c", {}))
    assert result.content[0].text == "ERROR: boom"


def test_tau_executor_respects_cancellation(fake_tau, monkeypatch):
    tau, tau_extension = fake_tau
    monkeypatch.setattr(tau_extension, "call_tool", lambda name, arguments: pytest.fail("should not run"))

    class Signal:
        def is_cancelled(self):
            return True

    tool = tau.tools[0]
    result = asyncio.run(tool.execute_fn("c", {}, signal=Signal()))
    assert result.content[0].text == "cancelled"


# --- hub gating ------------------------------------------------------------


def test_gated_repo_degrades_to_a_note(monkeypatch):
    from scholarly_tools import hub
    from scholarly_tools._http import HTTPError

    def boom(*args, **kwargs):
        raise HTTPError("HTTP 401", status=401, url="https://huggingface.co/api/models/org/model")

    monkeypatch.setattr(hub, "get_json", boom)
    monkeypatch.delenv("HF_TOKEN", raising=False)
    payload = hub.info("org/model")
    assert payload["results"] == []
    assert payload["totalCount"] == 0
    assert "gated" in payload["note"]
    assert "HF_TOKEN" in payload["note"]


def test_other_hub_errors_still_raise(monkeypatch):
    from scholarly_tools import hub
    from scholarly_tools._http import HTTPError

    monkeypatch.setattr(hub, "get_json", lambda *a, **k: (_ for _ in ()).throw(HTTPError("HTTP 404", status=404)))
    with pytest.raises(HTTPError):
        hub.info("org/missing")


# --- package surface -------------------------------------------------------


def test_public_surface_and_help():
    assert st.SCHEMA == "scholarly-tools/1"
    assert set(st.SOURCES) == {
        "openalex",
        "semanticscholar",
        "crossref",
        "arxiv",
        "pubmed",
        "europepmc",
        "biorxiv",
        "medrxiv",
    }
    for name in ("search", "get", "citations", "references", "fulltext", "bibtex", "command", "help_text"):
        assert callable(getattr(st, name))
    help_output = st.help_text()
    assert "openalex:" in help_output and "hf_read:" in help_output
