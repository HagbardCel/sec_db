# Architecture

## Overview

The SEC Scraper is organized as a layered Python application:

- `config`: typed runtime configuration.
- `collectors`: external source retrieval (SEC filings, constituents).
- `parsers`: normalization from raw filings to internal metrics.
- `storage`: SQLAlchemy models and repository-facing persistence concerns.
- `pipeline`: orchestration entrypoints and batch workflows.
- `dashboard`: read-only query and visualization layer.

Local development infrastructure uses Docker Compose to provision PostgreSQL
(`docker-compose.yml`, service `db`) for migrations, ingestion workflows, and
strict Phase 2 integration tests.

Primary flow for feasibility phase:

1. Fetch filing metadata/content from SEC.
2. Persist raw files under stable keys (`cik/accession_number`).
3. Parse metrics into normalized facts.
4. Persist normalized facts with idempotent constraints.
5. Query curated facts in Streamlit.

## Phase 1 Tracer Bullet Flow

Current implemented tracer path (single ticker, `AAPL`, latest `10-K`):

1. `pipeline.tracer.run_aapl_tracer` orchestrates collector, raw store, parser, and validator.
2. `collectors.sec_client.SecClient` sets SEC identity and retrieves filing facts via `edgar`,
   enforcing host-global throttle cadence and bounded retry for SEC-bound operations.
3. `collectors.raw_store.RawArtifactStore` writes raw payload to:
   `data/raw/{cik}/{accession_number}/facts.json`.
4. `parsers.metric_parser.parse_canonical_metrics` extracts canonical metrics:
   `revenue` and `net_income`.
5. `parsers.metric_parser.validate_metrics_against_payload` verifies parsed values
   are present in the originating raw facts payload.

### Raw Payload Contract (Phase 1)

The collector/parser boundary payload is a JSON-compatible dictionary:

- `filing`: filing metadata (`ticker`, `cik`, `accession_number`, `form_type`,
  `filing_date`, `report_period_end`, optional `accepted_at`).
- `facts`: list of fact rows with at least:
  `concept`, `numeric_value`/`value`, `unit`, `period_start`, `period_end`,
  `context_id`, and `decimals`.

CIK is treated as required filing identity in this flow. Missing/invalid CIK
is a hard error to preserve deterministic raw artifact path contracts.

### Offline Snapshot Strategy

Regression testing uses a two-tier data approach:

1. Live captures are written to `data/samples/sec_filings/` for local inspection
   and reproducibility. This path is git-ignored.
2. A deterministic snapshot fixture is exported to
   `tests/fixtures/aapl_latest_10k_live_snapshot.json` and used by offline
   integration/regression tests.
3. A committed fixture manifest (`*.manifest.json`) stores checksum and core
   filing metadata for regression governance and drift detection.

## Phase 2 Data Foundation Flow

Phase 2 introduces a dedicated persistence/query boundary while keeping the
Phase 1 tracer flow isolated:

1. `pipeline.ingest.ingest_parsed_facts` validates filing payload metadata and
   parsed metric inputs.
2. `storage.repositories.FilingIngestRepository` upserts `companies` and
   `filings`, then deterministically replaces fact rows for the accession.
3. `storage.repositories.MetricQueryRepository` provides "latest filing wins"
   reads for analytical history and trend views.
4. `storage.session` centralizes engine/session-factory setup from typed
   settings.
5. Parser output (`MetricFact`) carries DB-ready metadata (`decimals`,
   `fiscal_year`, `fiscal_period`) so ingest maps parsed facts directly.

## Phase 3 Engine and Scale Flow

Phase 3 adds a sequential batch orchestration path for a ticker universe subset:

1. `collectors.constituents.CuratedSubsetProvider` loads local normalized
   constituents from `resources/universe/sp500_subset.csv`.
2. `collectors.constituents.SecCompanyTickersProvider` provides a SEC
   `company_tickers.json` source for fallback retrieval.
3. `collectors.constituents.FallbackConstituentProvider` executes primary-first
   lookup and falls back on source failure/empties.
4. `pipeline.batch_ingest.run_batch_ingest` iterates selected tickers
   sequentially and isolates per-ticker failures.
5. Each successful ticker uses the existing Phase 2 path:
   fetch -> raw artifact save -> parse -> validate -> transactional ingest.
6. Batch summary output includes:
   - per-ticker status details
   - success/failure rate
   - per-metric filing coverage (`revenue`, `net_income`) hit rates.
7. `domain.batch.BatchRunSummary` is the single source of truth for report
   serialization + schema generation (versioned contract).
8. `config.logging.configure_batch_run_file_logging` emits run-scoped file
   logs:
   - full JSONL event telemetry for all batch stages
   - summary log for high-level operator status.

## Phase 4 Dashboard Exploration Flow

Phase 4 adds a read-only Streamlit presentation layer over curated metrics:

1. `dashboard.app.render_dashboard` loads selector data through
   `storage.repositories.MetricQueryRepository`.
2. Company selector options are sourced from stored fact-backed companies only.
3. Metric selector options are sourced per selected company and constrained to
   canonical metric names.
4. Trend and table views use the existing latest-wins metric history query.
5. All dashboard DB reads continue to use SQLAlchemy parameterized statements
   through repository methods (no inline SQL in UI callbacks).

## Database Schema

### Relationship Overview

- `companies` (1) -> (N) `filings`
- `filings` (1) -> (N) `financial_facts`
- `companies` (1) -> (N) `financial_facts`

The direct `companies` -> `financial_facts` key exists to simplify analytical
queries and enforce company-level idempotency constraints.

### Table Contracts

#### `companies`

Purpose: canonical company identity keyed by CIK.

- Key columns:
  - `cik` (PK): immutable SEC registrant key.
  - `ticker` (unique + indexed): convenient lookup key.
  - `name`, `industry`: descriptive metadata.

#### `filings`

Purpose: one row per unique SEC filing artifact.

- Key columns:
  - `id` (PK)
  - `company_cik` (FK -> `companies.cik`)
  - `accession_number` (unique): immutable filing identifier.
  - `form_type`, `filing_date`, `accepted_at`, `report_period_end`
  - `source_path`: filesystem pointer to raw artifact.

- Constraints/indexes:
  - unique constraint on `accession_number`
  - index on `(company_cik, filing_date)` for filing history queries

#### `financial_facts`

Purpose: normalized numeric facts extracted from filing XBRL contexts.

- Key columns:
  - `id` (PK)
  - `filing_id` (FK -> `filings.id`)
  - `company_cik` (FK -> `companies.cik`)
  - `accession_number`: copied for idempotency and auditability
  - period context: `period_start`, `period_end`, `fiscal_year`, `fiscal_period`
  - metric payload: `metric`, `value`, `unit`, `decimals`, `context_id`

- Constraints/indexes:
  - unique constraint on
    `(company_cik, metric, period_end, accession_number, unit, context_id)`
    to make re-ingesting the same filing idempotent.
  - index on `(company_cik, metric, period_end)` for trend queries.

### Restatements and "Latest Filing Wins"

Restatements are preserved by design because amended filings have distinct
`accession_number` values. Selection of the "latest" value is a query concern
and uses deterministic ordering for each `(company, metric, period_end)` key:

1. `accepted_at` descending (nulls last)
2. `filing_date` descending
3. `accession_number` descending

### Migration Policy

- All schema changes must go through Alembic migrations.
- Do not change schema directly in databases outside migrations.
- Model change + migration + doc update must be delivered together.
