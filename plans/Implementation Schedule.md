# SEC Data Pipeline: Implementation Schedule (Feasibility Focus)

## Phase 0: Engineering Foundation (Days 1-2)

Goal: establish a clean, lean, maintainable baseline before feature work.

Tasks:
1. Initialize Python project structure under `src/sec_scraper/` and `tests/`.
2. Configure typed settings, logging, and Alembic migrations.
3. Set up quality tooling: `ruff format`, `ruff check`, `mypy`, `pytest`, and `pytest-cov`.
4. Configure `pre-commit` hooks for lint/format/type checks.
5. Define and commit code rules in project docs.
6. Create `README.md` with local setup via `uv` and run commands for scraper, parser, tests, and lint checks.
7. Create `AGENTS.md` with coding standards, architecture boundaries, quality gates for Codex-generated changes, and review/testing expectations.

Exit criteria:
1. `ruff`, `mypy`, and `pytest` pass locally.
2. `pre-commit` hooks pass on a clean commit.
3. Initial Alembic migration is created and applied.
4. `README.md` and `AGENTS.md` are present and aligned with standards.

## Phase 1: Tracer Bullet (Days 2-3)

Goal: prove end-to-end feasibility for one ticker.

Status: Completed on February 10, 2026.

Tasks:
1. Pull latest AAPL filing(s) via SEC-compliant identity and throttled client.
2. Parse at least two canonical metrics (for example revenue and net income).
3. Validate parsed output against filing values for one known period.
4. Add one end-to-end test for fetch -> parse -> validate.
5. Add offline snapshot regression workflow (ignored live capture + committed deterministic fixture).

Exit criteria:
1. Parsed values match source filing for selected period.
2. End-to-end tracer test passes reliably.

## Phase 2: Data Foundation (Week 1)

Goal: persist normalized facts in PostgreSQL with idempotent behavior.

Tasks:
1. Define SQLAlchemy models for company, filings, and financial facts.
2. Add upsert logic keyed by filing metadata and period context.
3. Handle restatements so latest filing can be selected deterministically.
4. Build repository/query layer for downstream reads.
5. Add integration tests for insert/upsert/re-ingest scenarios.

Exit criteria:
1. Deterministic idempotent ingest behavior confirmed by tests.
2. Restated filings do not create ambiguous duplicate results.
3. Basic metric history query works for at least one ticker.

## Phase 3: Engine and Scale (Week 2)

Goal: scale ingestion from one ticker to a representative subset.

Status: Completed on February 10, 2026.

Tasks:
1. [x] Implement constituent provider abstraction with primary and fallback sources.
2. [x] Execute batch ingest for subset (for example, 50-100 tickers) using existing downloader controls.
3. [x] Track parse mapping coverage for key metrics.
4. [x] Add failure isolation so one ticker failure does not abort whole batch.
5. [x] Add run-scoped file logging and acceptance evidence workflow for live subset validation.

Exit criteria:
1. [x] Subset batch completes with acceptable failure rate.
2. [x] Rerun is idempotent.
3. [x] Mapping coverage report is generated for target metrics.

## Phase 4: Dashboard for Exploration (Week 3)

Goal: enable exploratory analysis from curated DB data.

Tasks:
1. Implement Streamlit app with ticker and metric selection.
2. Add parameterized query path through SQLAlchemy (no f-string SQL).
3. Provide trend chart and tabular metric view.
4. Add basic dashboard-level smoke test.

Exit criteria:
1. Dashboard renders DB-backed views for multiple tickers.
2. No hardcoded credentials or inline SQL interpolation.
3. Core exploratory flow is stable for feasibility demos.

## Deferred: Operations Hardening

Production hardening is intentionally deferred in this iteration and will be planned after feasibility has been validated.
