# 3. In-process rate limiter

Status: accepted (revisit for multi-replica)

A sliding-window limiter in memory keeps the stack to two services. It is per replica; a Redis-backed limiter is the upgrade path when scaling horizontally.
