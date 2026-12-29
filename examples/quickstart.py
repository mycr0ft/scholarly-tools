#!/usr/bin/env python3
"""Run a small literature review from the command line.

    python examples/quickstart.py "CRISPR base editing"

Everything here is standard library plus scholarly-tools. No key needed.
"""

from __future__ import annotations

import sys

import scholarly_tools as st


def main() -> int:
    query = " ".join(sys.argv[1:]) or "CRISPR base editing"
    print(f"\nquery: {query!r}\n")

    hits = st.search(query, source="openalex", limit=5)
    if not hits["results"]:
        print("no results; note:", hits.get("note"))
        return 1

    print(f"{len(hits['results'])} of {hits['totalCount']} works from OpenAlex")
    for i, work in enumerate(hits["results"], 1):
        print(f"  {i}. {work.get('year')}  {work.get('title')}")
        print(f"     {work.get('venue') or 'no venue'} · cited {work.get('cited_by_count')} · {work.get('doi')}")

    seed = hits["results"][0]
    print(f"\nwho cites the top hit ({seed['id']}):")

    citing = st.citations(seed["id"], limit=5)
    for work in citing["results"]:
        print(f"  {work.get('year')}  {work.get('title')}")

    print("\nand what it cites:")
    refs = st.references(seed["id"], limit=5)
    for work in refs["results"]:
        print(f"  {work.get('year')}  {work.get('title')}")

    doi = seed.get("doi")
    if doi:
        print("\nbibtex for the top hit:\n")
        print(st.bibtex(doi)["results"][0]["bibtex"])

    print(f"\nprovenance: {hits['provenance']['endpoints'][0]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
