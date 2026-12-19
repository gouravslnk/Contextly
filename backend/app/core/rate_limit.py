"""Sliding-window rate limiter (Redis-backed when configured, thread-safe in-memory fallback)."""
import threading
import time
from collections import defaultdict, deque

from fastapi import HTTPException, Request, status

from .config import REDIS_URL

_lock = threading.Lock()
_buckets: dict[str, deque[float]] = defaultdict(deque)
_redis_client = None

if REDIS_URL:
    try:
        import redis

        _redis_client = redis.Redis.from_url(REDIS_URL, socket_connect_timeout=1)
        _redis_client.ping()
    except Exception:
        _redis_client = None


def _client_ip(request: Request) -> str:
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def rate_limit(scope: str, max_requests: int, window_seconds: int = 60):
    """FastAPI dependency enforcing per-IP / per-user sliding window limits."""

    def dependency(request: Request):
        key = f"rl:{scope}:{_client_ip(request)}"
        now = time.time()

        if _redis_client is not None:
            try:
                pipe = _redis_client.pipeline()
                pipe.zremrangebyscore(key, 0, now - window_seconds)
                pipe.zadd(key, {f"{now}:{time.perf_counter_ns()}": now})
                pipe.zcard(key)
                pipe.expire(key, window_seconds + 5)
                _, _, count, _ = pipe.execute()
                if count > max_requests:
                    raise HTTPException(
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        detail=f"Rate limit exceeded for {scope}. Please wait before retrying.",
                        headers={"Retry-After": str(window_seconds)},
                    )
                return
            except HTTPException:
                raise
            except Exception:
                pass  # Fallback cleanly to in-memory limiter if Redis drops

        with _lock:
            q = _buckets[key]
            cutoff = now - window_seconds
            while q and q[0] < cutoff:
                q.popleft()
            if len(q) >= max_requests:
                raise HTTPException(
                    status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                    detail=f"Rate limit exceeded for {scope}. Please wait before retrying.",
                    headers={"Retry-After": str(window_seconds)},
                )
            q.append(now)

    return dependency
