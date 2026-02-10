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

## Phase 1 Tracer Bullet

Phase 1 implements a single-ticker tracer for `AAPL`:

1. Fetch latest `10-K` filing metadata from SEC with identity, host-global throttling, and bounded retry.
2. Download filing XBRL facts.
3. Persist raw payload to `data/raw/{cik}/{accession_number}/facts.json`.
4. Parse canonical `revenue` and `net_income` facts.
5. Validate parsed metrics against source facts from the same payload.

Run it with:

```bash
uv run python scripts/run_pipeline.py
```

Default automated coverage uses deterministic fixtures. Optional live testing
runs the full tracer path and is enabled explicitly:

```bash
SEC_SCRAPER_RUN_LIVE_SEC=1 uv run pytest -m live_sec
```

## Offline Snapshot Workflow

Use this flow to capture a live filing once and build offline regression data:

1. Capture latest filing into ignored local sample storage:
   ```bash
   make capture-fixture
   ```
2. Re-run offline regression tests against the committed snapshot fixture:
   ```bash
   uv run pytest tests/integration/test_offline_live_snapshot_regression.py -q
   ```

Data strategy:
- Full live capture is stored locally under `data/samples/sec_filings/` (ignored by git).
- Deterministic regression fixture is committed at
  `tests/fixtures/aapl_latest_10k_live_snapshot.json`.
- Fixture integrity/governance manifest is committed at
  `tests/fixtures/aapl_latest_10k_live_snapshot.manifest.json`.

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
