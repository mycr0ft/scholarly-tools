"""Hugging Face Hub: repo metadata, file listing, raw file reads."""

from __future__ import annotations

import os
from typing import Any

from ._envelope import envelope
from ._http import HTTPError, build_url, get_json, request
from ._util import clean_text, compact, truncate

API = "https://huggingface.co/api"
WEB = "https://huggingface.co"
DOCS = "https://huggingface.co/docs/hub/api"
REPO_TYPES = ("model", "dataset", "space")
MAX_FILE_BYTES = 400_000


def _headers() -> dict[str, str]:
    token = os.environ.get("HF_TOKEN", "").strip()
    return {"Authorization": f"Bearer {token}"} if token else {}


def _prefix(repo_type: str) -> str:
    return {"model": "models", "dataset": "datasets", "space": "spaces"}.get(repo_type, "models")


def _check(repo_type: str) -> str:
    repo_type = repo_type.lower().rstrip("s")
    if repo_type not in REPO_TYPES:
        raise ValueError(f"repo_type must be one of {REPO_TYPES}")
    return repo_type


def record(info: dict[str, Any], repo_type: str) -> dict[str, Any]:
    repo_id = info.get("id") or info.get("modelId")
    card = info.get("cardData") or {}
    return compact(
        source="huggingface",
        id=repo_id,
        repo_type=repo_type,
        task=info.get("pipeline_tag") or card.get("pipeline_tag"),
        library=info.get("library_name"),
        downloads=info.get("downloads"),
        likes=info.get("likes"),
        gated=info.get("gated"),
        private=info.get("private"),
        license=card.get("license"),
        tags=(info.get("tags") or [])[:20],
        updated=info.get("lastModified"),
        sha=info.get("sha"),
        url=f"{WEB}/{_prefix(repo_type)}/{repo_id}" if repo_id else None,
    )


def _access_denied(exc: HTTPError, repo_id: str, mode: str, url: str) -> dict[str, Any] | None:
    """Gated/private repos answer 401 without a token (and often with a wrong one)."""
    if exc.status not in (401, 403):
        return None
    hint = (
        "Set HF_TOKEN to a token that has access to it."
        if not os.environ.get("HF_TOKEN", "").strip()
        else "The configured HF_TOKEN does not grant access."
    )
    payload = envelope("huggingface", mode, repo_id, [], total=0, endpoints=[url], docs=[DOCS])
    payload["note"] = (
        f"{repo_id} is gated or private (HTTP {exc.status}); Hugging Face returns this for "
        f"repositories that require acceptance of terms. {hint}"
    )
    return payload


def info(repo_id: str, repo_type: str = "model") -> dict[str, Any]:
    repo_type = _check(repo_type)
    url = f"{API}/{_prefix(repo_type)}/{repo_id}"
    try:
        payload = get_json(url, headers=_headers())
    except HTTPError as exc:
        denied = _access_denied(exc, repo_id, "repo-info", url)
        if denied is None:
            raise
        return denied
    item = record(payload, repo_type)
    siblings = payload.get("siblings") or []
    if siblings:
        item["fileCount"] = len(siblings)
        item["files"] = [entry.get("rfilename") for entry in siblings[:40] if isinstance(entry, dict)]
    card = payload.get("cardData") or {}
    if card.get("datasets"):
        item["trainedOn"] = card["datasets"][:10]
    readme = payload.get("readme")
    if readme:
        item["readme"] = truncate(readme, 4000)
    return envelope("huggingface", "repo-info", repo_id, [item], total=1, endpoints=[url], docs=[DOCS])


def files(repo_id: str, repo_type: str = "model", path: str = "", recursive: bool = False) -> dict[str, Any]:
    repo_type = _check(repo_type)
    url = build_url(
        f"{API}/{_prefix(repo_type)}/{repo_id}/tree/main"
        + (f"/{path.strip('/')}" if path.strip("/") else ""),
        {"recursive": "true" if recursive else None},
    )
    payload = get_json(url, headers=_headers())
    results = []
    for entry in payload if isinstance(payload, list) else []:
        if not isinstance(entry, dict):
            continue
        results.append(
            compact(
                path=entry.get("path"),
                type=entry.get("type"),
                size=entry.get("size"),
                oid=(entry.get("oid") or "")[:12] or None,
            )
        )
    return envelope("huggingface", "repo-files", repo_id, results, total=len(results), endpoints=[url], docs=[DOCS])


def read_file(
    repo_id: str,
    path: str,
    repo_type: str = "model",
    revision: str = "main",
    max_chars: int = 20000,
) -> dict[str, Any]:
    repo_type = _check(repo_type)
    url = f"{WEB}/{_prefix(repo_type)}/{repo_id}/resolve/{revision}/{path.lstrip('/')}"
    raw, headers = request(url, headers=_headers(), max_bytes=MAX_FILE_BYTES, retries=1)
    content_type = headers.get("Content-Type", "")
    if content_type.startswith(("image/", "audio/", "video/")) or b"\x00" in raw[:2000]:
        item = compact(
            repo_id=repo_id,
            path=path,
            size=len(raw),
            content_type=content_type,
            binary=True,
            url=url,
            note="Binary file; content not returned.",
        )
        return envelope("huggingface", "read-file", path, [item], total=1, endpoints=[url], docs=[DOCS])
    text = raw.decode("utf-8", "replace")
    item = compact(
        repo_id=repo_id,
        path=path,
        size=len(raw),
        content_type=clean_text(content_type),
        binary=False,
        characters=len(text),
        text=truncate(text, max_chars),
        url=url,
    )
    return envelope("huggingface", "read-file", path, [item], total=1, endpoints=[url], docs=[DOCS])
