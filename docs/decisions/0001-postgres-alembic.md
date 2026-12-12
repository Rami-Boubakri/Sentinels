# 1. PostgreSQL with Alembic

Status: accepted

SQLite could not serialise concurrent audit appends or exercise real constraints. PostgreSQL runs in docker compose and in CI; schema changes go through Alembic. Audit appends take a transaction-scoped advisory lock so the hash chain stays linear under concurrency.
