"""Dependency-free HTTP helpers with retries, gzip, and polite rate limiting."""

from __future__ import annotations

import gzip
import json
import os
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

USER_AGENT = os.environ.get(
    "SCHOLARLY_USER_AGENT",
    "scholarly-tools/0.1 (agent tooling; +https://github.com/mycr0ft/scholarly-tools)",
)
DEFAULT_TIMEOUT = float(os.environ.get("SCHOLARLY_TIMEOUT", "30"))
RETRY_STATUSES = {408, 425, 429, 500, 502, 503, 504}


class HTTPError(RuntimeError):
    """Raised when a remote API fails after retries."""

    def __init__(self, message: str, status: int | None = None, url: str | None = None):
        super().__init__(message)
        self.status = status
        self.url = url


class RateLimiter:
    """Serialize calls and enforce a minimum interval between them."""

    def __init__(self, min_interval: float):
        self.min_interval = min_interval
        self._lock = threading.Lock()
        self._last = 0.0

    def wait(self) -> None:
        with self._lock:
            delay = self.min_interval - (time.monotonic() - self._last)
            if delay > 0:
                time.sleep(delay)
            self._last = time.monotonic()


def mailto() -> str:
    """Contact address for the polite pools (Crossref, OpenAlex, NCBI)."""
    return os.environ.get("SCHOLARLY_MAILTO", "").strip()


def build_url(base: str, params: dict[str, Any] | None = None) -> str:
    params = {k: v for k, v in (params or {}).items() if v is not None and v != ""}
    if not params:
        return base
    return f"{base}?{urllib.parse.urlencode(params, doseq=True)}"


def request(
    url: str,
    *,
    headers: dict[str, str] | None = None,
    data: bytes | None = None,
    timeout: float | None = None,
    retries: int = 2,
    max_bytes: int = 8_000_000,
) -> tuple[bytes, dict[str, str]]:
    """GET (or POST when data is given) with retries on 429/5xx."""
    hdrs = {"User-Agent": USER_AGENT, "Accept-Encoding": "gzip"}
    hdrs.update(headers or {})
    timeout = timeout or DEFAULT_TIMEOUT
    last_error: Exception | None = None
    for attempt in range(retries + 1):
        req = urllib.request.Request(url, headers=hdrs, data=data)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as response:
                raw = response.read(max_bytes)
                if response.headers.get("Content-Encoding", "").lower() == "gzip":
                    raw = gzip.decompress(raw)
                return raw, dict(response.headers)
        except urllib.error.HTTPError as exc:
            body = b""
            try:
                body = exc.read()[:2000]
                if (exc.headers.get("Content-Encoding", "") if exc.headers else "").lower() == "gzip":
                    body = gzip.decompress(body)
            except Exception:  # pragma: no cover - defensive
                pass
            last_error = HTTPError(
                f"HTTP {exc.code} from {url}: {body.decode('utf-8', 'replace')[:300]}",
                status=exc.code,
                url=url,
            )
            if exc.code in RETRY_STATUSES and attempt < retries:
                retry_after = exc.headers.get("Retry-After") if exc.headers else None
                delay = float(retry_after) if retry_after and retry_after.isdigit() else min(2**attempt, 8)
                time.sleep(delay)
                continue
            raise last_error from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last_error = HTTPError(f"request to {url} failed: {exc}", url=url)
            if attempt < retries:
                time.sleep(min(2**attempt, 8))
                continue
            raise last_error from None
    raise last_error or HTTPError(f"request to {url} failed", url=url)


def get_json(url: str, *, headers: dict[str, str] | None = None, **kwargs: Any) -> Any:
    raw, _ = request(url, headers={"Accept": "application/json", **(headers or {})}, **kwargs)
    try:
        return json.loads(raw.decode("utf-8"))
    except json.JSONDecodeError as exc:
        raise HTTPError(f"invalid JSON from {url}: {exc}", url=url) from None


def get_text(url: str, *, headers: dict[str, str] | None = None, **kwargs: Any) -> str:
    raw, _ = request(url, headers=headers, **kwargs)
    return raw.decode("utf-8", "replace")
