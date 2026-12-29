"""Small shared helpers: text cleanup, identifier normalisation, record shaping."""

from __future__ import annotations

import html
import re
from typing import Any, Iterable

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")
_DOI_PREFIX_RE = re.compile(r"^(?:https?://(?:dx\.)?doi\.org/|doi:\s*)", re.IGNORECASE)
_YEAR_RE = re.compile(r"(1[5-9]\d{2}|20\d{2})")


def compact(**fields: Any) -> dict[str, Any]:
    """Drop None and empty-string values; keep zeros, False and empty lists."""
    return {k: v for k, v in fields.items() if v is not None and v != ""}


def clean_text(value: Any) -> str | None:
    """Strip markup/entities and collapse whitespace. Returns None for empties."""
    if value is None:
        return None
    text = html.unescape(_TAG_RE.sub(" ", str(value)))
    text = _WS_RE.sub(" ", text).strip()
    return text or None


def truncate(text: str | None, limit: int) -> str | None:
    if text is None or len(text) <= limit:
        return text
    return text[:limit].rstrip() + " [...]"


def normalize_doi(value: Any) -> str | None:
    if not value:
        return None
    doi = _DOI_PREFIX_RE.sub("", str(value).strip())
    return doi.lower() or None


def year_of(*values: Any) -> int | None:
    for value in values:
        if value is None:
            continue
        if isinstance(value, int) and 1500 <= value <= 2100:
            return value
        match = _YEAR_RE.search(str(value))
        if match:
            return int(match.group(1))
    return None


def abstract_from_inverted_index(index: Any) -> str | None:
    """Rebuild an abstract from OpenAlex's abstract_inverted_index."""
    if not isinstance(index, dict) or not index:
        return None
    positions: list[tuple[int, str]] = []
    for word, offsets in index.items():
        if isinstance(offsets, list):
            positions.extend((int(offset), word) for offset in offsets)
    positions.sort()
    return clean_text(" ".join(word for _, word in positions))


def as_list(value: Any) -> list[Any]:
    if value is None:
        return []
    return value if isinstance(value, list) else [value]


def first(seq: Iterable[Any], default: Any = None) -> Any:
    for item in seq:
        return item
    return default


def dedupe(values: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    out: list[str] = []
    for value in values:
        key = value.strip().lower()
        if key and key not in seen:
            seen.add(key)
            out.append(value.strip())
    return out
