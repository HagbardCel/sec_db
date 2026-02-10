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
2. Ensure Docker Engine/Desktop is installed and running.
3. Create a local env file:
   ```bash
   cp .env.example .env
   ```
4. Start PostgreSQL in Docker Compose:
   ```bash
   make db-init
   ```
5. Sync dependencies:
   ```bash
   uv sync --all-groups
   ```
6. Run quality checks:
   ```bash
   make check
   ```

You can also run step-by-step:

```bash
make format
make lint
make typecheck
make test
make db-up
make db-wait
make db-upgrade
make ingest-fixture
make db-down
```

## Local PostgreSQL with Docker Compose

Start and initialize the local PostgreSQL container:

```bash
make db-init
```

If you already started the container and only need migrations:

```bash
make db-upgrade
```

Useful DB lifecycle commands:

```bash
make db-up
make db-logs
make db-down
make db-reset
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

## Phase 2 Data Foundation

Phase 2 adds a dedicated storage ingest/query layer:

1. `pipeline.ingest.ingest_parsed_facts` persists parsed metrics transactionally.
2. `storage.repositories.FilingIngestRepository` handles company/filing upsert
   and deterministic fact replacement per accession.
3. `storage.repositories.MetricQueryRepository` returns clean metric history
   using deterministic "latest filing wins" ordering.
4. Parser output now includes DB-ready metadata (`decimals`, `fiscal_year`,
   `fiscal_period`) so ingest maps parsed facts directly without rescanning raw
   payload rows.

Run fixture-based ingest end-to-end:

```bash
uv run python scripts/run_ingest.py --mode fixture
```

Run live ingest end-to-end (requires SEC identity):

```bash
uv run python scripts/run_ingest.py --mode live --ticker AAPL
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

Phase 2 ingestion integration tests require PostgreSQL from
`SEC_SCRAPER_TEST_DATABASE_URL` (or `SEC_SCRAPER_DATABASE_URL`) and fail fast
if PostgreSQL is unavailable:

```bash
make db-init
uv run pytest tests/integration/test_filing_ingest_repository.py tests/integration/test_metric_query_repository.py -q
```

Ingestion end-to-end tests:

```bash
uv run pytest tests/e2e/test_phase2_ingest_fixture_e2e.py -q
SEC_SCRAPER_RUN_LIVE_SEC=1 uv run pytest tests/e2e/test_phase2_ingest_live_sec_smoke.py -q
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
