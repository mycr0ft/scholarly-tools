"""Uniform response envelope shared by every source."""

from __future__ import annotations

from typing import Any, Iterable

SCHEMA = "scholarly-tools/1"


def envelope(
    source: str,
    mode: str,
    query: str,
    results: list[dict[str, Any]],
    *,
    total: int | None = None,
    has_more: bool | None = None,
    endpoints: Iterable[str] = (),
    docs: Iterable[str] = (),
    note: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    total_count = len(results) if total is None else int(total)
    payload: dict[str, Any] = {
        "schema": SCHEMA,
        "source": source,
        "mode": mode,
        "query": query,
        "totalCount": total_count,
        "returned": len(results),
        "hasMore": (len(results) < total_count) if has_more is None else bool(has_more),
        "results": results,
    }
    if note:
        payload["note"] = note
    payload.update({k: v for k, v in extra.items() if v not in (None, "", [])})
    payload["provenance"] = {"docs": list(docs), "endpoints": [e for e in endpoints if e]}
    return payload
