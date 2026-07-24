"""Redis-backed result cache with an in-memory TTL fallback.

Cached analysis results live for 6 hours so repeat scans of the same
URL skip scraping and model inference.
"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Optional
from urllib.parse import urlparse, urlunparse

CACHE_TTL_SECONDS = 6 * 60 * 60  # 6 hours
_MEMORY: dict[str, tuple[float, str]] = {}
_MEMORY_LOCK = threading.Lock()
_redis_client = None
_redis_checked = False


def _normalize_url(url: str) -> str:
    parsed = urlparse(url.strip())
    # Drop fragment; keep query (marketplace product IDs often live there)
    clean = parsed._replace(fragment="")
    return urlunparse(clean).rstrip("/").lower()


def cache_key_for_url(url: str) -> str:
    return f"ris:analysis:{_normalize_url(url)}"


def _get_redis():
    global _redis_client, _redis_checked
    if _redis_checked:
        return _redis_client
    _redis_checked = True
    try:
        import redis  # type: ignore

        url = os.environ.get("REDIS_URL", "redis://localhost:6379/0")
        client = redis.from_url(url, decode_responses=True, socket_connect_timeout=0.4)
        client.ping()
        _redis_client = client
    except Exception:
        _redis_client = None
    return _redis_client


def get_cached(url: str) -> Optional[dict[str, Any]]:
    key = cache_key_for_url(url)
    client = _get_redis()
    raw: Optional[str] = None
    if client is not None:
        try:
            raw = client.get(key)
        except Exception:
            raw = None
    if raw is None:
        with _MEMORY_LOCK:
            entry = _MEMORY.get(key)
            if entry is None:
                return None
            expires_at, payload = entry
            if expires_at < time.time():
                _MEMORY.pop(key, None)
                return None
            raw = payload
    try:
        data = json.loads(raw)
        if isinstance(data, dict):
            data["cached"] = True
            return data
    except (TypeError, json.JSONDecodeError):
        return None
    return None


def set_cached(url: str, payload: dict[str, Any]) -> None:
    key = cache_key_for_url(url)
    to_store = {k: v for k, v in payload.items() if k != "cached"}
    raw = json.dumps(to_store)
    client = _get_redis()
    if client is not None:
        try:
            client.setex(key, CACHE_TTL_SECONDS, raw)
        except Exception:
            pass
    with _MEMORY_LOCK:
        _MEMORY[key] = (time.time() + CACHE_TTL_SECONDS, raw)


def clear_all_cached() -> int:
    """Flush in-memory cache; also FLUSHDB keys with our prefix when Redis is up."""
    cleared = 0
    with _MEMORY_LOCK:
        cleared = len(_MEMORY)
        _MEMORY.clear()
    client = _get_redis()
    if client is not None:
        try:
            keys = client.keys("ris:analysis:*")
            if keys:
                client.delete(*keys)
                cleared = max(cleared, len(keys))
        except Exception:
            pass
    return cleared


def cache_backend_label() -> str:
    return "redis" if _get_redis() is not None else "memory"
