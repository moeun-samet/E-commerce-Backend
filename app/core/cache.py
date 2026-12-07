import threading
import time
from typing import Any, Optional


_CACHE_LOCK = threading.Lock()
_CACHE_STORE: dict[str, tuple[float, Any]] = {}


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
    expires_at = time.monotonic() + ttl_seconds
    with _CACHE_LOCK:
        _CACHE_STORE[key] = (expires_at, value)
    return value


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
