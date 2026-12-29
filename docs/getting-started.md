# Getting started

`scholarly-tools` gives an agent (or a script) the ability to search the
scientific literature, follow citations, pull open-access full text, format
BibTeX, convert PubMed IDs, and inspect Hugging Face model repos. Everything
speaks plain JSON over the public APIs. There are no hidden services, no
accounts, and no telemetry.

It is one dependency-free Python package with three ways in:

| You are | Use |
|---------|-----|
| writing a script or notebook | `import scholarly_tools as st` |
| running hermes | the MCP stdio server |
| running tau-agent | the native extension shim |
| running something else with MCP support | the MCP stdio server |

---

## 1. Install

Python 3.10 or newer. There is nothing else to install: the package uses only
the standard library.

**Isolated CLI install (recommended if you just want the tools):**

```bash
pipx install git+https://github.com/mycr0ft/scholarly-tools
```

**Or with uv:**

```bash
uv tool install git+https://github.com/mycr0ft/scholarly-tools
```

**Or into the current environment:**

```bash
pip install git+https://github.com/mycr0ft/scholarly-tools
```

**Or from a checkout, if you intend to hack on it:**

```bash
git clone https://github.com/mycr0ft/scholarly-tools
cd scholarly-tools
python -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
```

Check it:

```bash
scholarly-tools --version     # scholarly-tools 0.1.0
scholarly-tools               # prints usage
```

The command has four subcommands: `serve` (MCP stdio server), `list` (print the
tool schemas as JSON), `call` (invoke one tool from the shell) and `install-tau`
(write the tau extension shim).

---

## 2. Your first search

No API key, no setup:

```bash
scholarly-tools call scholarly_search '{"query": "CRISPR base editing", "limit": 3}'
```

That prints the full JSON envelope. Every call returns the same shape:

```json
{
  "schema": "scholarly-tools/1",
  "source": "openalex",
  "mode": "search",
  "query": "CRISPR base editing",
  "totalCount": 254376,
  "returned": 1,
  "hasMore": true,
  "results": [
    {
      "source": "openalex",
      "id": "W3161425918",
      "doi": "10.1038/s41586-021-03534-y",
      "title": "In vivo CRISPR base editing of PCSK9 durably lowers cholesterol in primates",
      "year": 2021,
      "date": "2021-05-19",
      "authors": ["Kiran Musunuru", "Alexandra C. Chadwick", "Taiji Mizoguchi", "..."],
      "venue": "Nature",
      "type": "article",
      "cited_by_count": 911,
      "open_access": {"is_oa": false, "status": "closed"},
      "url": "https://openalex.org/W3161425918"
    }
  ],
  "provenance": {
    "docs": ["https://docs.openalex.org/"],
    "endpoints": ["https://api.openalex.org/works?search=CRISPR+base+editing&per-page=1&select=id%2Cdoi%2C..."]
  }
}
```

Two fields are there for verifiability: `provenance.endpoints` is the exact URL
that produced the records, and `note` (when present) explains any degradation,
for example a Crossref timeout that fell back to OpenAlex.

`hasMore` tells you whether to page on, and `totalCount` is the source's own
count, which differs between indexes for the same query. Don't compare them.

---

## 3. From Python

```python
import scholarly_tools as st

hits = st.search("graph neural networks", source="crossref", limit=5, from_date="2023-01-01")
for r in hits["results"]:
    print(r["year"], r["title"][:70], r.get("doi"))
```

The functions you will actually reach for:

| Call | What it does |
|------|--------------|
| `st.search(query, source=..., limit=..., *, from_date=..., to_date=..., open_access_only=True, work_type=...)` | search eight indexes |
| `st.get("10.1038/s41586-020-2649-2")` | one record from DOI / PMID / PMCID / arXiv id / OpenAlex id |
| `st.citations("W2741809807", limit=20)` | works that cite this one |
| `st.references("W2741809807", limit=20)` | works this one cites |
| `st.fulltext("PMC9046468", max_chars=8000)` | open-access full text, sectioned |
| `st.bibtex("10.1038/s41586-020-2649-2")` | BibTeX entry |
| `st.authors("Jennifer Doudna")` / `st.venues("Nature")` | OpenAlex author and venue profiles |
| `st.convert_ids("35486828", id_type="pmid")` | PMID / PMCID / DOI conversion |
| `st.related("35486828")` | PubMed similar-articles links |
| `st.citation_match(journal="Nature", year=2022, volume="604", first_page="123", author="Doudna")` | match a bare citation to real records |
| `st.preprint("10.1101/2024.05.28.596311")` / `st.preprint_published(...)` | bioRxiv/medRxiv lookup, and where it was later published |
| `st.hub_info("openai-community/gpt2")`, `st.hub_files(...)`, `st.hub_read(..., "README.md")` | Hugging Face model, dataset, or space |

`search()` takes `sort="cited"` or `sort="newest"` on the sources that support
it, and `source` accepts `openalex`, `semanticscholar`, `crossref`, `arxiv`,
`pubmed`, `europepmc`, `biorxiv`, `medrxiv`.

### A realistic pipeline

```python
import scholarly_tools as st

seed = st.get("10.1038/s41586-021-03534-y", source="openalex")["results"][0]
print(seed["id"], seed["title"])        # W3161425918 ...

citing = st.citations(seed["id"], limit=25)
for work in citing["results"][:5]:
    print(work["year"], work["title"][:60])
```

`citations` and `references` want an OpenAlex id (`W…`); a DOI is resolved for
you, but passing the `W…` id avoids one extra request. `st.get()` without a
`source` routes DOIs to Crossref, which is fine for metadata but does not carry
OpenAlex ids, so ask for `source="openalex"` when you plan to walk the citation
graph.

---

## 4. hermes (MCP)

Register the server with the absolute path of the installed binary:

```bash
hermes mcp add scholarly-tools -- "$(command -v scholarly-tools)" serve
hermes mcp test scholarly-tools
```

`hermes mcp test` should report the server name and ten tools. If the tools are
not enabled after you answer the prompt, run `hermes mcp enable scholarly-tools`.

The tools appear to the model as `scholarly_search`, `scholarly_paper`,
`scholarly_citations`, `scholarly_fulltext`, `scholarly_bibtex`,
`scholarly_people`, `scholarly_ids`, `scholarly_command`, `hub_repo_info` and
`hub_repo_files`. Ask for "search OpenAlex for base editing and summarise the
top three results" and the agent has what it needs.

---

## 5. tau-agent (native extension)

```bash
scholarly-tools install-tau
```

That writes `~/.tau/extensions/scholarly_tools.py`, a three-line shim that puts
this installation's `src/` on `sys.path` and calls
`scholarly_tools.tau_extension.setup(tau)`. Do not copy `tau_extension.py` by
hand: its relative imports only resolve inside the package.

Pass a directory or a `.py` path to install somewhere else:

```bash
scholarly-tools install-tau ~/.tau/extensions
```

tau picks the tools up at startup or on `/reload`. There is no subprocess and no
MCP hop: each tool is an `AgentTool` whose executor runs the blocking HTTP call
in a worker thread, so the event loop stays free and cancellation is honoured
between requests.

If the checkout moves, re-run `install-tau`. If you installed with pipx and
later upgrade, re-run it too, since the shim records an absolute path.

---

## 6. Any other MCP client

The server is JSON-RPC 2.0 over stdin/stdout, protocol `2025-06-18` (it also
accepts `2025-03-26` and `2024-11-05` clients). A typical client config:

```json
{
  "mcpServers": {
    "scholarly-tools": {
      "command": "scholarly-tools",
      "args": ["serve"]
    }
  }
}
```

It understands both newline-delimited JSON and `Content-Length:` framing, so
older clients work unchanged. To inspect the wire yourself:

```bash
printf '%s\n' \
  '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-06-18","capabilities":{},"clientInfo":{"name":"probe","version":"0"}}}' \
  '{"jsonrpc":"2.0","method":"notifications/initialized"}' \
  '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' \
  | scholarly-tools serve
```

---

## 7. The command DSL

One tool, many verbs, chosen by a prefix in the query string. This is the
original Feynman ergonomics, and it is handy when an agent has to pick a tool
without a schema lookup: `scholarly_command` takes the whole string.

```
openalex: CRISPR off-target        year_from=2024 open_access_only=true
semantic: protein folding          limit=10 sort=cited
crossref: graph neural nets        work_type=journal-article
arxiv: diffusion models            sort=newest
pubmed: CAR-T persistence          from=2023-01-01
europepmc: mRNA vaccine            sort=cited
biorxiv: 2024-06-01..2024-06-30

doi:10.1038/s41586-020-2649-2      pmid:35486828      pmcid:PMC9046468
openalex_citations:W2741809807     openalex_references:W2741809807
fulltext:PMC9046468                bibtex:10.1038/s41586-020-2649-2
convert:35486828 id_type=pmid      related:35486828
citation journal=Nature year=2022 volume=604 first_page=123 author=Doudna
hf:meta-llama/Llama-3-8B           hf_files:openai-community/gpt2
```

`st.help_text()` prints the same table at runtime.

---

## 8. API keys and politeness

Nothing is required. All environment variables are optional:

| Variable | Effect |
|----------|--------|
| `SCHOLARLY_MAILTO` | your email goes into the polite pool for OpenAlex, Crossref and NCBI |
| `SCHOLARLY_USER_AGENT` | override the identifying User-Agent |
| `SCHOLARLY_TIMEOUT` | per-request timeout in seconds (default 30) |
| `OPENALEX_API_KEY` | OpenAlex premium |
| `SEMANTIC_SCHOLAR_API_KEY` | higher Semantic Scholar limits |
| `NCBI_API_KEY`, `NCBI_EMAIL` | 10 requests/sec instead of 3 |
| `HF_TOKEN` | gated and private Hugging Face repos |

Setting `SCHOLARLY_MAILTO` is the single most useful thing you can do if you
plan to run many queries: those three services put identified traffic in a
faster, more forgiving pool.

Requests are rate limited per host, retried with backoff on 408/425/429/5xx, and
`Retry-After` is honoured. NCBI and arXiv are deliberately slow.

---

## 9. When something looks wrong

**Empty `results` with a `note`.** The source degraded. Crossref timeouts fall
back to OpenAlex, arXiv failures to Semantic Scholar, Semantic Scholar to
OpenAlex. The `note` names what happened and `source` names who answered.

**`totalCount` is huge and records are irrelevant.** Crossref in particular
matches loosely; pass a quoted phrase or switch to `openalex` or `pubmed`,
which rank better for biomedical and physics topics.

**bioRxiv keyword search returns Europe PMC preprints.** bioRxiv's API has no
keyword search. Date ranges (`2024-06-01..2024-06-30`) hit bioRxiv's own listing
endpoint; keyword queries are served by Europe PMC's preprint index and the
payload says so.

**`fulltext` gives you an abstract.** Europe PMC only serves full XML for
open-access articles and returns 500 for the rest. You get the indexed abstract
plus a note saying so.

**A Hugging Face repo comes back empty with a note about gating.** Gated and
private repos answer 401/403 to anonymous requests. Set `HF_TOKEN` or accept
the note.

**429s under load.** Set `SCHOLARLY_MAILTO`, or add the matching `*_API_KEY`.
The limiters are per process, so several parallel agents will each get their
own budget against a shared per-IP quota.

---

## 10. Where things live

```
src/scholarly_tools/
  api.py            public functions, prefix dispatch, source fallbacks
  _envelope.py      the scholarly-tools/1 result envelope
  _http.py          urllib + rate limiting + retry + HTTPError
  _util.py          DOI normalisation, inverted-index abstracts, cleaning
  sources/          one module per index (openalex, pubmed, arxiv_, ...)
  hub.py            Hugging Face Hub
  mcp_server.py     JSON-RPC stdio server + CLI
  tau_extension.py  ExtensionAPI.register_tool adapter
```

Adding an index means writing `sources/<name>.py` with a `search()` and
`get()` that return an envelope, then registering it in `api.SOURCES`. Nothing
else needs to change for the MCP and tau surfaces to see it: both are generated
from the same function table.

Tests:

```bash
pip install -e ".[dev]"
pytest              # 33 offline tests, no network
pytest -m live      # 11 checks against the real APIs, about a minute
```
