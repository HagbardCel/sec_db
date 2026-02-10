# SEC Scraper

Python-first SEC EDGAR feasibility project.

Current scope is feasibility: build a clean and maintainable end-to-end path for
filing download, XBRL parsing, PostgreSQL loading, and exploratory dashboarding.
Production hardening is intentionally deferred.

## Stack

- Python 3.12+
- `uv` for environment/dependency management
- PostgreSQL 16
- SQLAlchemy + Alembic
- Streamlit

## Repository Layout

```text
src/sec_scraper/
  config/       # App settings and configuration
  domain/       # Typed domain entities and contracts
  collectors/   # SEC and constituent source adapters
  parsers/      # XBRL extraction and metric normalization
  storage/      # DB models, migrations, repositories
  pipeline/     # Orchestration and workflow steps
  dashboard/    # Streamlit UI and query layer
tests/
  unit/
  integration/
  e2e/
plans/          # Planning documents
```

## Quick Start

1. Install `uv` and Python 3.12.
2. Create a local env file:
   ```bash
   cp .env.example .env
   ```
3. Sync dependencies:
   ```bash
   uv sync --all-groups
   ```
4. Run quality checks:
   ```bash
   make check
   ```

You can also run step-by-step:

```bash
make format
make lint
make typecheck
make test
make db-upgrade
```

## Development Rules (Summary)

- No hardcoded secrets or SEC identity strings.
- No `print()` in application code; use `logging`.
- No string-interpolated SQL; use SQLAlchemy parameterized queries.
- Public functions and methods must be type annotated.
- Every bug fix includes a regression test.

## SEC Compliance

Set `SEC_SCRAPER_SEC_IDENTITY` in `.env` with a valid contact identity, e.g.
`Your Name your.email@example.com`.

## Planning Docs

- `plans/SEC Scraper Plan.md`
- `plans/Implementation Schedule.md`

## Project Docs

- `ARCHITECTURE.md`
- `CONTRIBUTING.md`
