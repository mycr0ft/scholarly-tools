# scholarly-tools

Agent-agnostic scholarly literature and model-hub tools: one dependency-free
Python core, plus an MCP stdio server and a native tau-agent extension.

Built as a work-alike of the tooling in [Companion-Inc/feynman](https://github.com/Companion-Inc/feynman)
(their TypeScript `research-tools` extensions), reimplemented in Python so that
both **hermes** and **tau-agent** can use the same capability surface, with no
runtime dependencies and no telemetry.

## What you get

| Tool | Purpose |
|------|---------|
| `scholarly_search` | Topic/author/venue search across 8 indexes with date and open-access filters |
| `scholarly_paper` | One record from a DOI, PMID, PMCID, arXiv id or OpenAlex id |
| `scholarly_citations` | Forward citations or backward references for one work |
| `scholarly_fulltext` | Sectioned open-access full text (Europe PMC JATS) |
| `scholarly_bibtex` | BibTeX from Crossref for a DOI |
| `scholarly_people` | OpenAlex author profiles or venue records |
| `scholarly_ids` | NCBI ID conversion, similar-articles links, bare-citation matching |
| `scholarly_command` | The single-entry command DSL (`pmid:35486828`, `fulltext:PMC9046468`, ...) |
| `hub_repo_info` | Hugging Face model/dataset/space metadata and model card |
| `hub_repo_files` | Hugging Face file listing and text-file reads |

Sources: OpenAlex, Semantic Scholar, Crossref, arXiv, PubMed (E-utilities),
Europe PMC, bioRxiv, medRxiv. Hugging Face Hub is exposed separately because it
is a model hub, not a literature database.

Every result is a normalised envelope:

```json
{
  "schema": "scholarly-tools/1",
  "source": "openalex",
  "mode": "search",
  "query": "CRISPR off-target",
  "totalCount": 12844,
  "returned": 10,
  "hasMore": true,
  "results": [ { "title": "...", "doi": "10.1038/...", "pmid": "35486828", "authors": ["..."], "year": 2024, "venue": "...", "citationCount": 81, "url": "https://..." } ],
  "provenance": { "docs": ["https://docs.openalex.org/"], "endpoints": ["https://api.openalex.org/works?search=..."] }
}
```

`provenance.endpoints` is the exact URL used, so claims stay checkable. When a
source degrades, the payload carries `fallbackNote` naming what happened and
which index served the records instead.

## Install

```bash
poetry install            # or: uv pip install -e .
```

Python 3.10+. No third-party runtime dependencies (stdlib `urllib` only).

## Use from hermes (MCP)

```bash
hermes mcp add scholarly-tools -- /path/to/venv/bin/scholarly-tools serve
hermes mcp test scholarly-tools     # 10 tools discovered
```

Or without a console script:

```bash
hermes mcp add scholarly-tools -- python -m scholarly_tools.mcp_server serve
```

The registration prompt asks which tools to enable; answer `y` (or pipe `y` when
scripting, there is no `--yes` flag). CLI checks that need no client at all:

```bash
scholarly-tools list
scholarly-tools call scholarly_search '{"query": "CRISPR off-target", "limit": 3}'
```

## Use from tau-agent (native extension)

```bash
poetry run scholarly-tools install-tau        # writes ~/.tau/extensions/scholarly_tools.py
```

The generated shim puts this checkout's `src/` on `sys.path` and delegates to
`tau_extension.setup(tau)`; re-run it if the checkout moves, or pip-install the
package into tau's environment and import `scholarly_tools.tau_extension`
directly. Do not copy `tau_extension.py` by hand (relative imports break outside
the package). tau picks the tools up on next start or `/reload`; each becomes an
`AgentTool` whose executor runs the blocking HTTP request in a worker thread, so
there is no subprocess and no MCP hop.

## Use from Python

```python
import scholarly_tools as st

st.search("graph neural networks", source="crossref", limit=5, from_date="2023-01-01")
st.get("10.1038/s41586-020-2649-2")          # Crossref, OpenAlex fallback
st.get("35486828")                            # PubMed
st.citations("W2741809807", limit=20)
st.fulltext("PMC9046468", max_chars=8000)
st.command("pubmed: CAR-T persistence year_from=2023 limit=5")
```

## Command DSL

One entry point, mode chosen by an in-query prefix (Feynman's pattern, kept so a
single tool covers many verbs):

```
openalex: CRISPR off-target   year_from=2024 open_access_only=true
semantic: protein folding     limit=10 sort=cited
crossref: graph neural nets   work_type=journal-article
arxiv: diffusion models       sort=newest
pubmed: CAR-T persistence     from=2023-01-01
biorxiv: 2024-01-01..2024-01-31
doi:10.1038/s41586-020-2649-2
pmid:35486828
openalex_citations:W2741809807 limit=20
fulltext:PMC9046468
bibtex:10.1038/s41586-020-2649-2
hf:meta-llama/Llama-3-8B
```

## Environment

All optional; nothing is required for anonymous use.

| Variable | Effect |
|----------|--------|
| `SCHOLARLY_MAILTO` | Polite-pool `mailto` for OpenAlex/Crossref/NCBI |
| `SCHOLARLY_USER_AGENT` | Override the identifying User-Agent |
| `SCHOLARLY_TIMEOUT` | Per-request timeout in seconds (default 30) |
| `OPENALEX_API_KEY` | OpenAlex premium key |
| `SEMANTIC_SCHOLAR_API_KEY` | Higher Semantic Scholar limits |
| `NCBI_API_KEY`, `NCBI_EMAIL` | 10 req/s instead of 3 for E-utilities |
| `HF_TOKEN` | Gated/private Hugging Face repos |

Secrets are read from the environment only; they are never written to disk and
never echoed into results or provenance.

## Behaviour notes

- Serialised rate limiting per host, retry with backoff on 408/425/429/5xx,
  `Retry-After` honoured. NCBI and arXiv get deliberately slow gates.
- Crossref failures fall back to OpenAlex, arXiv to Semantic Scholar, Semantic
  Scholar to OpenAlex; the payload says so.
- bioRxiv/medRxiv have no keyword search API, so keyword queries route to
  Europe PMC's preprint index (`SRC:PPR`) and say so in `note`; a date range of
  the form `YYYY-MM-DD..YYYY-MM-DD` hits bioRxiv's own listing endpoint.
- No telemetry of any kind.

## Tests

```bash
poetry install -E dev
poetry run pytest              # 33 offline tests, no network
poetry run pytest -m live      # 11 live checks against the real APIs
```

The live suite asserts real behaviour, not just "did not raise": citation and
reference directions must return disjoint sets of works, a public HF repo must
resolve, a gated one must degrade to a note.

## Licence

MPL-2.0. The upstream Feynman implementation is MIT; this is an independent
Python implementation of the same public APIs, not a port of its source.
