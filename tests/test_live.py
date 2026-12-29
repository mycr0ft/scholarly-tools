"""Live API checks. Opt in with `poetry run pytest -m live`."""

from __future__ import annotations

import pytest

import scholarly_tools as st

pytestmark = pytest.mark.live


def test_openalex_search_returns_records():
    payload = st.search("CRISPR base editing", "openalex", 3)
    assert payload["schema"] == "scholarly-tools/1"
    assert payload["results"], "no results"
    assert payload["results"][0]["title"]
    assert payload["provenance"]["endpoints"]


def test_crossref_search_returns_dois():
    payload = st.search("base editing", "crossref", 3)
    assert payload["results"]
    assert any(item.get("doi") for item in payload["results"])


def test_arxiv_topic_search():
    payload = st.search("cat:cs.LG robot learning", "arxiv", 3)
    assert payload["results"]
    assert payload["results"][0]["title"]


def test_pubmed_and_europepmc():
    pubmed = st.search("base editing", "pubmed", 3)
    assert pubmed["results"]
    epmc = st.search("base editing", "europepmc", 3)
    assert epmc["results"]


def test_semantic_scholar_search():
    payload = st.search("base editing", "semanticscholar", 3)
    assert payload["results"]


def test_identifier_lookup_paths():
    assert st.get("10.1038/s41586-020-2649-2")["results"]
    assert st.get("2309.08600", "arxiv")["results"]
    assert st.get("W2741809807", "openalex")["results"]


def test_citation_directions_differ():
    cited = st.citations("W2741809807", 3)
    refs = st.references("W2741809807", 3)
    assert cited["results"] and refs["results"]
    cited_ids = {item.get("id") for item in cited["results"]}
    ref_ids = {item.get("id") for item in refs["results"]}
    assert not cited_ids & ref_ids


def test_fulltext_open_access():
    payload = st.fulltext("PMC7029759", 500)
    assert payload["results"] or payload.get("note")


def test_preprint_lookup_and_listing():
    listing = st.search("2024-06-01..2024-06-02", "biorxiv", 3)
    assert listing["results"]
    doi = listing["results"][0]["doi"]
    assert st.get(doi, "biorxiv")["results"]


def test_huggingface_hub_public_repo():
    payload = st.hub_info("openai-community/gpt2")
    assert payload["results"]
    assert payload["results"][0]["id"] == "openai-community/gpt2"


def test_huggingface_gated_repo_degrades():
    payload = st.hub_info("meta-llama/Llama-3-8B")
    assert payload["results"] == []
    assert "gated" in payload["note"].lower()
