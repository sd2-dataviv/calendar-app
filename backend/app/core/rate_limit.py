"""Small in-memory fixed-window rate limiter for sensitive endpoints (login/register).

Per-process only; for multi-instance deployments swap for a Redis-backed limiter.
"""
import threading
import time
from collections import defaultdict

from fastapi import Request

from app.core.config import settings
from app.core.errors import RateLimitError

_lock = threading.Lock()
_hits: dict[str, list[float]] = defaultdict(list)


def reset_rate_limits() -> None:
    with _lock:
        _hits.clear()


def auth_rate_limit(request: Request) -> None:
    if not settings.rate_limit_enabled:
        return
    client = request.client.host if request.client else "unknown"
    key = f"{request.url.path}:{client}"
    now = time.monotonic()
    window = 60.0
    with _lock:
        recent = [t for t in _hits[key] if now - t < window]
        if len(recent) >= settings.auth_rate_limit_per_minute:
            _hits[key] = recent
            raise RateLimitError("Too many attempts. Please wait a minute and try again.")
        recent.append(now)
        _hits[key] = recent
