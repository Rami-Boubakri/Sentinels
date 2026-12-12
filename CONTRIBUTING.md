# Contributing

1. Create a branch from `main`.
2. Backend: `cd backend && uv sync && uv run pre-commit install` (optional), then `uv run ruff check . && uv run mypy src && uv run pytest`. Tests need a Postgres database (see README).
3. Frontend: `cd frontend && npm ci && npm run lint && npm run build`.
4. Use conventional commit messages (`feat:`, `fix:`, `docs:`, `refactor:`, `test:`, `chore:`).
5. Any change to the injection signatures must keep `uv run python scripts/redteam_eval.py` at zero false positives; add new attack samples to `redteam/build_dataset.py`.
6. Schema changes need an Alembic migration (`uv run alembic revision --autogenerate -m "..."`).
