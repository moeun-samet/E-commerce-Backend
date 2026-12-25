import hashlib
import json
import threading
import time
from typing import Any, Optional, Tuple


_CACHE_LOCK = threading.Lock()
_CACHE_STORE: dict[str, tuple[float, Any]] = {}
_MAX_CACHE_ENTRIES = 1500


def cache_get(key: str) -> Optional[Any]:
    now = time.monotonic()
    with _CACHE_LOCK:
        entry = _CACHE_STORE.get(key)
        if not entry:
            return None
        expires_at, value = entry
        if now >= expires_at:
            _CACHE_STORE.pop(key, None)
            return None
        return value


def cache_set(key: str, value: Any, ttl_seconds: float = 60.0) -> Any:
    now = time.monotonic()
    expires_at = now + ttl_seconds
    with _CACHE_LOCK:
        if len(_CACHE_STORE) >= _MAX_CACHE_ENTRIES:
            expired = [k for k, (exp, _) in _CACHE_STORE.items() if now >= exp]
            for k in expired:
                _CACHE_STORE.pop(k, None)
            if len(_CACHE_STORE) >= _MAX_CACHE_ENTRIES:
                # Drop oldest inserted keys to keep RAM bounded on 512MB instances
                for k in list(_CACHE_STORE.keys())[: _MAX_CACHE_ENTRIES // 4]:
                    _CACHE_STORE.pop(k, None)
        _CACHE_STORE[key] = (expires_at, value)
    return value


def cache_set_json_bytes(
    key: str,
    payload: Any,
    ttl_seconds: float = 60.0,
) -> Tuple[bytes, str]:
    """Serialize payload to compact UTF-8 JSON bytes + weak ETag once and store in RAM."""
    body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    etag = f'W/"{hashlib.blake2b(body, digest_size=8).hexdigest()}"'
    cache_set(key, (body, etag), ttl_seconds=ttl_seconds)
    return body, etag


def invalidate_catalog_cache() -> None:
    with _CACHE_LOCK:
        for k in list(_CACHE_STORE.keys()):
            if k.startswith(("products:", "categories:", "branches:", "catalog:")):
                _CACHE_STORE.pop(k, None)


def invalidate_user_cache(user_id: Optional[int] = None) -> None:
    with _CACHE_LOCK:
        if user_id is None:
            for k in list(_CACHE_STORE.keys()):
                if k.startswith("user:auth:"):
                    _CACHE_STORE.pop(k, None)
        else:
            _CACHE_STORE.pop(f"user:auth:{user_id}", None)
