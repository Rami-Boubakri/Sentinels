# 5. Redis-backed sliding-window rate limiter with in-memory fallback

Status: accepted. Supersedes [ADR 0003](0003-in-memory-rate-limiter.md).

## Context

The in-process limiter counted requests per replica, so N replicas allowed up to N times the configured
limit, and counters were lost on restart.

## Decision

- When `REDIS_URL` is set, limits are enforced in Redis with a sliding-window log: each key is a sorted
  set of request timestamps. Expired members are removed, the count is checked and the new hit is added
  inside one Lua script, so concurrent replicas cannot exceed the limit.
- Each key expires after one window (`PEXPIRE`), so idle keys do not accumulate.
- If Redis is unreachable or returns an error, the request is limited by the in-process sliding window
  instead (fail-safe: the API stays protected and available). The switch is logged once as a warning,
  and Redis is retried after 30 seconds.
- When `REDIS_URL` is empty the in-process limiter is used, unchanged.
- `docker-compose.yml` runs `redis:7-alpine` with a health check and sets
  `REDIS_URL=redis://redis:6379/0` for the backend. Redis holds only counters, with persistence disabled.

## Consequences

- Limits are consistent across replicas while Redis is healthy.
- During a Redis outage limits become per replica again, as in ADR 0003.
- Redis adds one network round trip per limited request (login and event intake).
