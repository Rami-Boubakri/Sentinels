"""Sliding-window rate limiter (per IP and per user).

Backends:
- ``InMemoryRateLimiter``: per-process counters (single replica).
- ``RedisRateLimiter``: sorted-set sliding window shared by every replica, updated atomically
  by a Lua script (see docs/decisions/0005-redis-rate-limiter.md).

When ``REDIS_URL`` is configured the limiter uses Redis and falls back to the in-memory
window automatically (and retries Redis periodically) if Redis is unreachable.
"""

from __future__ import annotations

import threading
import time
import uuid
from collections import defaultdict, deque
from typing import Any, Protocol

from sentinels.config import get_settings
from sentinels.logging import get_logger

log = get_logger("sentinels.rate_limit")

try:
    from redis.exceptions import RedisError as _RedisError
except ImportError:  # pragma: no cover - redis is a declared dependency
    _RedisError = ConnectionError  # type: ignore[assignment,misc]

# Failures that trigger the in-memory fallback: connection problems, timeouts, server errors,
# and errors raised by the Lua script or an unexpected response shape.
_REDIS_FAILURES: tuple[type[BaseException], ...] = (
    _RedisError,
    OSError,
    TimeoutError,
    ValueError,
    TypeError,
    IndexError,
    KeyError,
)

# Atomic sliding-window log stored in a sorted set scored by request time (milliseconds).
_SLIDING_WINDOW_LUA = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
local count = redis.call('ZCARD', key)
if count >= limit then
  local oldest = redis.call('ZRANGE', key, 0, 0, 'WITHSCORES')
  local retry = window
  if oldest[2] then
    retry = window - (now - tonumber(oldest[2]))
  end
  return {0, retry}
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window)
return {1, 0}
"""


class RateLimiter(Protocol):
    def hit(self, key: str, limit: int, now: float | None = None) -> tuple[bool, int]: ...

    def reset(self) -> None: ...


class SlidingWindowRateLimiter:
    """In-process sliding-window limiter."""

    def __init__(self, window_seconds: float = 60.0) -> None:
        self.window = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)
        self._lock = threading.Lock()

    def hit(self, key: str, limit: int, now: float | None = None) -> tuple[bool, int]:
        """Register a hit. Returns (allowed, retry_after_seconds)."""
        now = time.monotonic() if now is None else now
        with self._lock:
            bucket = self._hits[key]
            while bucket and now - bucket[0] >= self.window:
                bucket.popleft()
            if len(bucket) >= limit:
                return False, max(1, int(self.window - (now - bucket[0])) + 1)
            bucket.append(now)
            return True, 0

    def reset(self) -> None:
        with self._lock:
            self._hits.clear()


InMemoryRateLimiter = SlidingWindowRateLimiter


class RedisRateLimiter:
    """Distributed sliding-window limiter backed by Redis sorted sets."""

    def __init__(self, client: Any, window_seconds: float = 60.0, prefix: str = "sentinels:rl:") -> None:
        self.client = client
        self.window = window_seconds
        self.prefix = prefix
        self._script = client.register_script(_SLIDING_WINDOW_LUA)

    def hit(self, key: str, limit: int, now: float | None = None) -> tuple[bool, int]:
        now_ms = int((time.time() if now is None else now) * 1000)
        window_ms = int(self.window * 1000)
        allowed, retry_ms = self._script(
            keys=[self.prefix + key], args=[now_ms, window_ms, limit, uuid.uuid4().hex]
        )
        if int(allowed) == 1:
            return True, 0
        return False, max(1, int(int(retry_ms) / 1000) + 1)

    def reset(self) -> None:
        keys = list(self.client.scan_iter(match=self.prefix + "*", count=500))
        if keys:
            self.client.delete(*keys)


class ResilientRateLimiter:
    """Redis limiter with automatic fail-safe fallback to an in-memory window."""

    def __init__(
        self,
        redis_limiter: RedisRateLimiter,
        memory_limiter: SlidingWindowRateLimiter | None = None,
        retry_seconds: float = 30.0,
    ) -> None:
        self.redis = redis_limiter
        self.memory = memory_limiter or SlidingWindowRateLimiter(redis_limiter.window)
        self.retry_seconds = retry_seconds
        self._degraded_until = 0.0
        self._lock = threading.Lock()

    @property
    def degraded(self) -> bool:
        return time.monotonic() < self._degraded_until

    def hit(self, key: str, limit: int, now: float | None = None) -> tuple[bool, int]:
        if not self.degraded:
            try:
                result = self.redis.hit(key, limit, now)
            except _REDIS_FAILURES as exc:  # any Redis/network failure must not take the API down
                with self._lock:
                    first = not self.degraded
                    self._degraded_until = time.monotonic() + self.retry_seconds
                if first:
                    log.warning(
                        "rate limiter falling back to in-memory window",
                        extra={"error": type(exc).__name__, "retry_seconds": self.retry_seconds},
                    )
            else:
                return result
        return self.memory.hit(key, limit)

    def reset(self) -> None:
        self.memory.reset()
        if not self.degraded:
            try:
                self.redis.reset()
            except _REDIS_FAILURES as exc:
                log.debug("redis reset skipped", extra={"error": type(exc).__name__})


def build_limiter(redis_url: str, window_seconds: float = 60.0) -> RateLimiter:
    if not redis_url:
        return SlidingWindowRateLimiter(window_seconds)
    import redis

    client = redis.Redis.from_url(
        redis_url, socket_connect_timeout=0.5, socket_timeout=0.5, decode_responses=True
    )
    return ResilientRateLimiter(RedisRateLimiter(client, window_seconds))


limiter: RateLimiter = build_limiter(get_settings().redis_url)
