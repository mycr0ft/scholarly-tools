# scholarly-tools

**Literature and model-hub tools for AI agents.** Search eight scholarly
indexes, follow citations, pull open-access full text, format BibTeX, convert
PubMed identifiers, and inspect Hugging Face repos. One dependency-free Python
package, three ways in: a plain library, an MCP server, and a tau-agent
extension.

[![tests](https://github.com/mycr0ft/scholarly-tools/actions/workflows/tests.yml/badge.svg)](https://github.com/mycr0ft/scholarly-tools/actions/workflows/tests.yml)
[![python](https://img.shields.io/badge/python-3.10%2B-blue)](pyproject.toml)
[![licence: MPL-2.0](https://img.shields.io/badge/licence-MPL--2.0-blue)](LICENSE)

- **No runtime dependencies.** Standard library only, so it installs in any
  agent sandbox, container, or bare interpreter.
- **No telemetry.** Nothing is reported anywhere but the public APIs you query.
- **No account needed.** All eight sources work anonymously; optional keys only
  raise limits.
- **Verifiable by construction.** Every result carries the exact endpoint URLs
  that produced it.

New here? Start with **[docs/getting-started.md](docs/getting-started.md)**.

---

## Install

Python 3.10+. Nothing else.

```bash
pipx install git+https://github.com/mycr0ft/scholarly-tools      # CLI on PATH
# or
uv tool install git+https://github.com/mycr0ft/scholarly-tools
# or into the current environment
pip install git+https://github.com/mycr0ft/scholarly-tools
```

From a checkout, to hack on it:

```bash
git clone https://github.com/mycr0ft/scholarly-tools && cd scholarly-tools
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
```

## Thirty-second tour

```bash
scholarly-tools call scholarly_search '{"query": "base editing", "limit": 3}'
```

```bash
scholarly-tools call scholarly_command '{"command": "fulltext:PMC9046468 max_chars=600"}'
```

Or from Python:

```python
import scholarly_tools as st

hits = st.search("base editing", source="openalex", limit=5)
for work in hits["results"]:
    print(work["year"], work["title"], work.get("doi"))
```

A real run of `python examples/quickstart.py "base editing"`:

```
5 of 7939863 works from OpenAlex
  1. 2020  Base editing: advances and therapeutic opportunities
     Nature Reviews Drug Discovery · cited 560 · 10.1038/s41573-020-0084-6
  2. 2021  In vivo somatic cell base editing and prime editing
     Molecular Therapy · cited 220 · 10.1016/j.ymthe.2021.09.002
  ...

who cites the top hit (W3093469725):
  2024  Exploring treatment options in cancer: tumor treatment strategies
  2023  CRISPR technology: A decade of genome editing is only the beginning
  ...
and what it cites:
  2015  Rapid and highly efficient mammalian cell engineering via Cas9 protein transfection
  ...
```

## The envelope

Every call, from every surface, returns the same JSON shape:

```json
{
  "schema": "scholarly-tools/1",
  "source": "openalex",
  "mode": "search",
  "query": "base editing",
  "totalCount": 7939863,
  "returned": 5,
  "hasMore": true,
  "results": [{ "id": "W3093469725", "doi": "10.1038/s41573-020-0084-6",
                "title": "...", "year": 2020, "venue": "...",
                "authors": ["..."], "cited_by_count": 560, "url": "..." }],
  "note": "only present when something degraded",
  "provenance": {
    "docs": ["https://docs.openalex.org/"],
    "endpoints": ["https://api.openalex.org/works?search=base+editing&per-page=5&..."]
  }
}
```

`provenance.endpoints` is the evidence trail: you can paste it into a browser
and see what the agent saw. `note` explains any fallback, e.g. a Crossref
timeout served by OpenAlex instead.

## What is in the box

| Source | Search | Get | Citations | References | Full text |
|--------|--------|-----|-----------|------------|-----------|
| OpenAlex | yes | yes | yes | yes | abstract |
| Semantic Scholar | yes | yes | — | — | abstract |
| Crossref | yes | yes | — | — | abstract, BibTeX |
| arXiv | yes | yes | — | — | abstract, PDF link |
| PubMed | yes | yes | — | — | abstract, related |
| Europe PMC | yes | yes | — | — | JATS full text (open access) |
| bioRxiv / medRxiv | date range | yes | — | — | abstract, published-in |
| Hugging Face Hub | — | metadata | — | — | files, model card |

Plus: `convert_ids` (PMID/PMCID/DOI), `citation_match` (turn a bare
bibliographic reference into a DOI), `authors`/`venues` (OpenAlex profiles).

## Use from hermes (MCP)

```bash
hermes mcp add scholarly-tools -- "$(command -v scholarly-tools)" serve
hermes mcp test scholarly-tools          # expect ten tools
```

Ten tools are exposed: `scholarly_search`, `scholarly_paper`,
`scholarly_citations`, `scholarly_fulltext`, `scholarly_bibtex`,
`scholarly_people`, `scholarly_ids`, `scholarly_command`, `hub_repo_info`,
`hub_repo_files`. If the prompt asks whether to enable them, answer `y` (there
is no `--yes` flag), or run `hermes mcp enable scholarly-tools` afterwards.

## Use from tau-agent (native extension)

```bash
scholarly-tools install-tau              # writes ~/.tau/extensions/scholarly_tools.py
```

The generated shim points at this installation and registers the same ten
tools through tau's `ExtensionAPI`, in-process, no subprocess and no MCP hop.
Re-run the command if you move the checkout or upgrade the package. Pass a
directory or a `.py` path to install elsewhere. Do not copy
`tau_extension.py` by hand: its relative imports only resolve inside the
package.

## Any other MCP client

```json
{ "mcpServers": { "scholarly-tools": { "command": "scholarly-tools", "args": ["serve"] } } }
```

JSON-RPC 2.0 over stdio, protocol `2025-06-18`, and it also accepts
`2025-03-26` and `2024-11-05` clients plus legacy `Content-Length:` framing.

## Command DSL

One tool, verb in the prefix, options as `key=value`:

```
openalex: CRISPR off-target     year_from=2024 open_access_only=true
semantic: protein folding       limit=10 sort=cited
crossref: graph neural nets     work_type=journal-article
arxiv: diffusion models         sort=newest
pubmed: CAR-T persistence       from=2023-01-01
biorxiv: 2024-06-01..2024-06-30
doi:10.1038/s41586-020-2649-2    pmid:35486828    pmcid:PMC9046468
fulltext:PMC9046468             bibtex:10.1038/s41586-020-2649-2
convert:35486828 id_type=pmid   related:35486828
citation journal=Nature year=2022 volume=604 first_page=123 author=Doudna
hf:openai-community/gpt2        hf_files:openai-community/gpt2
```

`scholarly_tools.help_text()` prints the same table at runtime.

## Optional environment variables

| Variable | Effect |
|----------|--------|
| `SCHOLARLY_MAILTO` | put your email in the polite pool for OpenAlex, Crossref, NCBI |
| `SCHOLARLY_USER_AGENT` | override the identifying User-Agent |
| `SCHOLARLY_TIMEOUT` | per-request timeout, seconds (default 30) |
| `OPENALEX_API_KEY`, `SEMANTIC_SCHOLAR_API_KEY` | higher rate limits |
| `NCBI_API_KEY`, `NCBI_EMAIL` | 10 requests/sec instead of 3 |
| `HF_TOKEN` | gated and private Hugging Face repos |

Nothing is required and no value ever leaves the process except in the request
header it belongs to.

## Behaviour under load

Per-host serialised rate limiting, `Retry-After` honoured, backoff with jitter
on 408/425/429/5xx, bounded response size. NCBI and arXiv are deliberately
slow, as their terms ask. When a source fails, `search()` falls back to another
index and records both the failure and the substitute in `note`, rather than
raising into the agent loop.

## Tests

```bash
pip install -e ".[dev]"
pytest              # 33 offline tests, no network, under a second
pytest -m live      # 11 checks against the real APIs, about a minute
```

The offline suite pins the envelope, the ID normalisation, the prefix
dispatcher, gated-repo degradation, and a full JSON-RPC round trip over pipes.
The live suite asserts real behaviour: citation and reference directions return
disjoint works, a known public Hugging Face repo resolves, a gated one degrades
to a note instead of raising.

## Credits

The tool surface, the `scholarly-tools/1` envelope, and the single-tool prefix
dispatch follow the research tools in
[Companion-Inc/feynman](https://github.com/companion-inc/feynman) (MIT). This is
an independent Python implementation with no shared code; Feynman's telemetry is
deliberately not ported.

## Licence

MPL-2.0. See [LICENSE](LICENSE).
