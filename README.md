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
make ingest-batch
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

1. Fetch latest annual filing metadata (prefer `10-K`, fallback `20-F`/`40-F`) from SEC with identity, host-global throttling, and bounded retry.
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

## Phase 3 Engine and Scale

Phase 3 extends ingestion to a sequential ticker batch flow:

1. Constituent provider abstraction with curated subset and SEC fallback.
2. Per-ticker failure isolation with deterministic rerun behavior.
3. Parse coverage reporting for canonical target metrics.

Run the default batch workflow:

```bash
make ingest-batch
```

Run explicit variants:

```bash
uv run python scripts/run_batch_ingest.py --provider sec --limit 50
uv run python scripts/run_batch_ingest.py --provider curated --ticker AAPL --ticker MSFT
uv run python scripts/run_batch_ingest.py --provider sec --limit 50 --acceptance-check
uv run python scripts/run_batch_ingest.py --provider sec --limit 50 --acceptance-check --min-revenue-hit-rate 0.8 --min-net-income-hit-rate 0.75 --skip-policy strict
```

Batch reports are written to `SEC_SCRAPER_BATCH_REPORT_DIR` (default
`data/reports/`) and include per-metric coverage hit rates, explicit per-ticker
`status` (`success`/`failed`/`skipped`), and clear skip reasons. The CLI also
writes a schema artifact (`phase3_batch_report.schema.json`) that defines and
locks the report contract. Batch runs also emit run-scoped logs under
`SEC_SCRAPER_LOG_DIR` (default `data/logs/`):

- `batch_<run_id>.jsonl`: full structured stage/event telemetry.
- `batch_<run_id>.summary.log`: concise operator summary.

Logging includes parse-stage details (`raw_fact_count`, candidate alias counts,
selected canonical rows, validation outcomes, ingestion counts/durations), plus
clear `ticker_skipped` and run-level `batch_skipped_summary` events.

Skip policy:
- `--skip-policy strict` (default): only deterministic preflight skips are
  allowed (`duplicate_ticker`, invalid ticker/CIK format, and requested ticker
  not found in the selected provider universe).
- All non-clear cases are attempted and reported as `failed` if processing
  cannot complete.

Phase 3 deterministic tests:

```bash
uv run pytest tests/unit/test_batch_acceptance.py tests/unit/test_batch_ingest.py tests/unit/test_batch_logging.py tests/unit/test_batch_report_schema.py tests/integration/test_phase3_batch_idempotency.py tests/e2e/test_phase3_batch_fixture_e2e.py -q
```

Optional live SEC smoke coverage for Phase 3 (env-gated):

```bash
SEC_SCRAPER_RUN_LIVE_SEC=1 uv run pytest tests/e2e/test_phase3_batch_live_sec_smoke.py -q
```

Live acceptance evidence run (representative subset, 50-100 tickers):

```bash
SEC_SCRAPER_RUN_LIVE_SEC=1 make phase3-acceptance-live
```

The live acceptance wrapper defaults to:
- `--provider sec`
- `--skip-policy strict`
- `--min-revenue-hit-rate 0.8`
- `--min-net-income-hit-rate 0.75`

Note: for representative acceptance runs, prefer `--provider sec`. The
`fallback` provider is primary-first and will return curated rows when the
curated universe is non-empty.

## Phase 4 Dashboard for Exploration

Phase 4 adds a lightweight Streamlit UI over the read-side query repository:

1. Ticker selector populated from DB-backed companies with available facts.
2. Metric selector populated for the selected company.
3. Trend chart and resolved latest-wins history table.

Run the dashboard:

```bash
make dashboard
```

Or directly:

```bash
uv run streamlit run src/sec_scraper/dashboard/app.py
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
