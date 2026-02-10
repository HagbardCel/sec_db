# Contributing

## Local Setup

1. Install Python 3.12+ and `uv`.
2. Create environment config:
   ```bash
   cp .env.example .env
   ```
3. Install dependencies:
   ```bash
   make sync
   ```

## Daily Workflow

Run these before opening a PR:

```bash
make check
```

Useful commands:

```bash
make format
make lint
make typecheck
make test
make db-upgrade
```

## Schema Change Policy

Any database schema change must include all of the following:

1. SQLAlchemy model update in `src/sec_scraper/storage/`.
2. Alembic migration under `alembic/versions/`.
3. Documentation updates in `ARCHITECTURE.md` and related docs.
4. Tests that cover the changed behavior (constraints, relationships, queries).

PR checklist item:

- [ ] Schema docs and migration updated for every model/schema change.

## Coding Rules

- Public functions and methods require type annotations.
- Avoid `print()` in application code; use logging.
- Use parameterized SQLAlchemy queries only.
- Keep module responsibilities aligned with architectural boundaries in `AGENTS.md`.
