# 3. In-process rate limiter

Status: superseded by [ADR 0005](0005-redis-rate-limiter.md)

A sliding-window limiter in memory keeps the stack to two services. It is per replica; a Redis-backed limiter is the upgrade path when scaling horizontally.
