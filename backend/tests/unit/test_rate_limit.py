from __future__ import annotations

import os
import time

import fakeredis
import pytest
import redis

from sentinels.security.rate_limit import (
    RedisRateLimiter,
    ResilientRateLimiter,
    SlidingWindowRateLimiter,
    build_limiter,
)


def _exercise(lim, prefix: str) -> None:  # type: ignore[no-untyped-def]
    key = f"{prefix}:{time.time_ns()}"
    assert [lim.hit(key, 3, now=1000.0)[0] for _ in range(3)] == [True, True, True]
    allowed, retry = lim.hit(key, 3, now=1010.0)
    assert not allowed and 1 <= retry <= 61
    # Window slides: the first hits expire after 60 s.
    assert lim.hit(key, 3, now=1060.5)[0]
    # Keys are independent.
    assert lim.hit(key + ":other", 1, now=1060.5)[0]
    assert not lim.hit(key + ":other", 1, now=1060.6)[0]


def test_in_memory_sliding_window() -> None:
    lim = SlidingWindowRateLimiter()
    _exercise(lim, "mem")
    lim.reset()
    assert lim.hit("after-reset", 1)[0]


def test_in_memory_default_clock_and_retry_after() -> None:
    lim = SlidingWindowRateLimiter(window_seconds=30)
    assert lim.hit("k", 1) == (True, 0)
    allowed, retry = lim.hit("k", 1)
    assert not allowed and 1 <= retry <= 31


@pytest.fixture(params=["fake", "real"])
def redis_client(request):  # type: ignore[no-untyped-def]
    if request.param == "fake":
        client = fakeredis.FakeRedis(decode_responses=True)
    else:
        url = os.environ.get("TEST_REDIS_URL", "redis://localhost:6379/3")
        client = redis.Redis.from_url(url, decode_responses=True, socket_connect_timeout=0.5)
        try:
            client.ping()
        except redis.RedisError:
            pytest.skip("local redis-server not available")
    yield client
    client.flushdb()


def test_redis_sliding_window(redis_client) -> None:  # type: ignore[no-untyped-def]
    lim = RedisRateLimiter(redis_client)
    _exercise(lim, "redis")
    assert any(True for _ in redis_client.scan_iter(match="sentinels:rl:*"))
    lim.reset()
    assert not any(True for _ in redis_client.scan_iter(match="sentinels:rl:*"))


def test_redis_shared_across_instances(redis_client) -> None:  # type: ignore[no-untyped-def]
    a, b = RedisRateLimiter(redis_client), RedisRateLimiter(redis_client)
    key = f"shared:{time.time_ns()}"
    assert a.hit(key, 2)[0] and b.hit(key, 2)[0]
    assert not a.hit(key, 2)[0] and not b.hit(key, 2)[0]


def test_redis_sets_ttl(redis_client) -> None:  # type: ignore[no-untyped-def]
    lim = RedisRateLimiter(redis_client, prefix="ttl:")
    lim.hit("k", 5)
    assert 0 < redis_client.pttl("ttl:k") <= 60_000


class _BrokenRedis:
    def register_script(self, _script: str):  # type: ignore[no-untyped-def]
        def run(**_: object) -> None:
            raise redis.ConnectionError("redis down")

        return run

    def scan_iter(self, **_: object):  # type: ignore[no-untyped-def]
        raise redis.ConnectionError("redis down")


def test_fallback_to_memory_when_redis_errors(caplog: pytest.LogCaptureFixture) -> None:
    lim = ResilientRateLimiter(RedisRateLimiter(_BrokenRedis()), retry_seconds=60)
    with caplog.at_level("WARNING"):
        assert lim.hit("fb", 2)[0]
        assert lim.hit("fb", 2)[0]
        assert not lim.hit("fb", 2)[0]
    assert lim.degraded
    assert sum("falling back" in r.message for r in caplog.records) == 1
    lim.reset()


def test_fallback_recovers_after_retry_window() -> None:
    broken = ResilientRateLimiter(RedisRateLimiter(_BrokenRedis()), retry_seconds=0.0)
    assert broken.hit("x", 1)[0]
    assert not broken.degraded  # retry window already elapsed, Redis is tried again


def test_fallback_with_unreachable_real_server() -> None:
    client = redis.Redis.from_url("redis://127.0.0.1:6399/0", socket_connect_timeout=0.2, socket_timeout=0.2)
    lim = ResilientRateLimiter(RedisRateLimiter(client))
    assert lim.hit("unreachable", 1)[0]
    assert lim.degraded
    assert not lim.hit("unreachable", 1)[0]


def test_build_limiter_selects_backend() -> None:
    assert isinstance(build_limiter(""), SlidingWindowRateLimiter)
    assert isinstance(build_limiter("redis://localhost:6379/3"), ResilientRateLimiter)
