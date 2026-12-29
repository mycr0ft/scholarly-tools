# Changelog

All notable changes to this project are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project
adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [0.1.0] - 2026-12-28

First public release.

### Added

- `scholarly_tools` core library: `search`, `get`, `citations`, `references`,
  `fulltext`, `bibtex`, `authors`, `venues`, `preprint`, `preprint_published`,
  `citation_match`, `convert_ids`, `related`, `hub_info`, `hub_files`,
  `hub_read`, plus the prefix `command()` entry point, all returning the
  `scholarly-tools/1` envelope with `provenance.endpoints`.
- Eight literature sources: OpenAlex, Semantic Scholar, Crossref, arXiv,
  PubMed E-utilities, Europe PMC, bioRxiv, medRxiv.
- Hugging Face Hub: repo metadata and model card, file listing, bounded text
  file reads. Gated or private repos degrade to a note instead of raising.
- MCP stdio server (`scholarly-tools serve`): JSON-RPC 2.0, protocol
  `2025-06-18`, accepting `Content-Length:` and newline framing, ten tools.
- tau-agent extension (`scholarly-tools install-tau`), registering the same ten
  tools through `ExtensionAPI.register_tool`.
- CLI: `serve`, `list`, `call`, `install-tau`.
- Politeness controls: per-host serialised rate limiting, `Retry-After`,
  backoff on 408/425/429/5xx, `mailto` polite pool, optional API keys.
- Tests: 33 offline (no network) and 11 live checks that assert real
  behaviour, such as citation and reference directions returning disjoint
  works, and gated Hugging Face repos degrading rather than raising.
- No runtime dependencies and no telemetry.
