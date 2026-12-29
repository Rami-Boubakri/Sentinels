## Summary
<!-- Describe what changed and why. -->

## Type of change
- [ ] Bug fix (`fix:`)
- [ ] New feature (`feat:`)
- [ ] Security hardening
- [ ] Documentation (`docs:`)
- [ ] CI / release tooling (`ci:` / `chore:`)

## Checklist
- [ ] Backend checks pass (`uv run ruff check . && uv run ruff format --check . && uv run mypy src && uv run pytest --cov`)
- [ ] Red-team evaluation passes with zero false positives (`uv run python scripts/redteam_eval.py --check`)
- [ ] Frontend checks pass (`npm run lint && npx tsc --noEmit && npm run build`)
- [ ] Schema changes include an Alembic migration
- [ ] No secrets, tokens, or `.env*` files included
