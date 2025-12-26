# Contributing

1. `make install` sets up a virtual environment, dev dependencies and pre-commit hooks.
2. Make your change with tests. Business logic belongs in `services/`, not in routers.
3. `make lint test` must pass. CI also checks that migrations apply on PostgreSQL.
4. Schema change? Run `alembic revision --autogenerate -m "..."` and review the file.
   API change? Run `python scripts/export_openapi.py` so `docs/openapi.json` stays current (CI checks it).
5. Use [Conventional Commits](https://www.conventionalcommits.org): `feat:`, `fix:`, `refactor:`,
   `test:`, `docs:`, `ci:`, `chore:`, `perf:`.
