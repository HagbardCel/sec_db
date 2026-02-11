# Project Plan: Automated SEC EDGAR Scraper and Financial Dashboard

## 1. Executive Summary

This plan defines a Python-first SEC data pipeline to evaluate feasibility quickly while still enforcing clean engineering standards from day one. The system will:

1. Retrieve SEC 10-K and 10-Q filings for a defined universe of companies.
2. Parse key financial metrics from XBRL into PostgreSQL.
3. Expose the data in a lightweight Streamlit dashboard.

Primary goal for now: prove end-to-end feasibility with high code quality and maintainability.

Explicitly deferred for now: operations hardening (long-running scheduler strategy, Raspberry Pi production tuning, and full production runbooks).

## 2. Scope and Non-Goals (Current Iteration)

### In Scope

1. End-to-end ingestion for a representative company set.
2. Clean domain/data model and idempotent loading behavior.
3. Strong quality baseline (linting, formatting, typing, tests, docs).
4. Basic dashboard for exploratory analysis.

### Out of Scope (Deferred)

1. Production-grade deployment hardening.
2. Host-level scheduling and HA concerns.
3. Raspberry Pi optimization details.

## 3. Key Challenges and Mitigations

| Challenge | Impact | Mitigation Strategy |
| --- | --- | --- |
| SEC rate limits and fair access policy | IP blocking, unstable ingestion | Centralized HTTP client, bounded retries, and global throttle target of 5 requests/sec. Always set compliant identity string from environment. |
| XBRL tag inconsistency across issuers | Data quality drift | Canonical metric mapping (`mappings.json`) with source tag aliases and unit checks. |
| Filing revisions (10-K/A, 10-Q/A) | Duplicate or stale values | Idempotent upsert strategy keyed by filing metadata and period context; latest filing wins per metric-period view. |
| Constituent source volatility/quality | Missing or stale universe | Provider abstraction with at least one primary source and one fallback source, both normalized to a common schema. |

## 4. Overall Strategy (ELT)

1. Reference step: retrieve the ticker universe via a source adapter.
2. Extract step: download filings with `edgartools` using SEC-compliant identity and throttling.
3. Load raw step: persist source artifacts under stable keys (`data/raw/{cik}/{accession_number}/`).
4. Transform step: parse and normalize facts, then write typed records to PostgreSQL.
5. Present step: query curated views from Streamlit for trends and comparisons.

## 5. Stack and Tooling

1. Language: Python 3.12+
2. Dependency manager: `uv`
3. Database: PostgreSQL 16
4. ORM/migrations: SQLAlchemy + Alembic
5. Dashboard: Streamlit
6. Resilience: Tenacity
7. Containerization: Docker Compose

## 6. Phase 0 Engineering Foundation (Required Before Feature Work)

Phase 0 is mandatory and focused on establishing a clean, lean, maintainable codebase.

### 6.1 Baseline Setup

1. Create `src/` package layout and `tests/` mirrors.
2. Add typed settings management via `pydantic-settings`.
3. Add structured logging configuration (no `print()` in app code).
4. Configure Alembic from the start (no schema-by-hand drift).
5. Create `README.md` with quick start, prerequisites, and developer workflow.
6. Create `AGENTS.md` with explicit Codex guidance on architecture, coding standards, lint/test commands, and review expectations.

### 6.2 Linters, Type Checks, and Formatting

1. Formatter and linter: `ruff` (`ruff format` + `ruff check`).
2. Type checking: `mypy` (start strict on core modules; broaden over time).
3. Tests: `pytest` + `pytest-cov`.
4. Local automation: `pre-commit` hooks for `ruff format`, `ruff check`, `mypy` (targeted), and basic file hygiene.

### 6.3 Recommended Code Rules

1. Public functions and methods must have type hints.
2. All I/O boundaries (HTTP, DB rows, parser outputs) must be validated via typed models.
3. No string-interpolated SQL; use SQLAlchemy parameterized queries.
4. No hardcoded secrets or SEC identity; use environment variables.
5. Keep functions small and side effects explicit; isolate network and DB access behind interfaces.
6. Every module needs a short top-level docstring describing purpose.
7. Every bug fix requires at least one regression test.

### 6.4 Suggested `pyproject.toml` Policy (Initial)

```toml
[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "F", "W", "I", "UP", "B", "SIM"]

[tool.mypy]
python_version = "3.12"
warn_return_any = true
warn_unused_configs = true
disallow_untyped_defs = true
no_implicit_optional = true
strict_equality = true

[tool.pytest.ini_options]
addopts = "-q --cov=src --cov-report=term-missing"
testpaths = ["tests"]
```

## 7. Target Project Structure

```text
sec-platform/
├── .env.example
├── docker-compose.yml
├── pyproject.toml
├── uv.lock
├── alembic.ini
├── alembic/
├── data/
│   ├── raw/
│   └── samples/
│       └── sec_filings/
├── src/sec_scraper/
│   ├── config/
│   ├── domain/
│   ├── collectors/
│   ├── parsers/
│   ├── storage/
│   ├── pipeline/
│   └── dashboard/
├── scripts/
└── tests/
    ├── unit/
    ├── integration/
    └── e2e/
```

## 8. Feasibility Roadmap (Updated)

### Phase 0 (Days 1-2): Engineering Foundation

Goal: establish quality baseline and scaffolding.

Status: Completed on February 10, 2026.

Exit criteria:
1. [x] `ruff`, `mypy`, and `pytest` run clean locally.
2. [x] Pre-commit hooks configured and executable (hook fetching depends on network access).
3. [x] Initial Alembic migration created.
4. [x] `README.md` and `AGENTS.md` exist and are aligned with project coding standards.

### Phase 1 (Days 2-3): Tracer Bullet

Goal: pull latest AAPL filing and parse two canonical metrics.

Status: Completed on February 10, 2026.
Implementation checklist: [x] Completed end-to-end tracer and offline regression workflow.

Delivered scope notes:
1. Implemented SEC-compliant identity, bounded retry, and throttle controls in
   the downloader wrapper during Phase 1.
2. Added two-tier regression data strategy:
   - local ignored live captures under `data/samples/sec_filings/`
   - committed deterministic snapshot fixture for offline integration/regression
     testing.
3. Expanded canonical revenue aliases to cover current live AAPL filings
   (`RevenueFromContractWithCustomerExcludingAssessedTax`).

Exit criteria:
1. [x] Metrics match SEC filing payload values for one selected period via
   parse/validate checks on captured filing data.
2. [x] End-to-end tracer path (`fetch -> parse -> validate`) is covered by an
   optional live test; deterministic fixture and offline snapshot tests provide
   stable default CI coverage.

### Phase 2 (Week 1): Data Foundation

Goal: persist parsed facts in PostgreSQL with idempotent behavior.

Status: Completed on February 10, 2026.
Implementation checklist: [x] Completed transactional ingest, repository query layer, and ingestion E2E coverage.

Delivered scope notes:
1. Added transactional persistence path (`ingest_parsed_facts`) with deterministic
   company/filing upsert and filing-fact replacement semantics.
2. Added read/query repository with deterministic latest-wins restatement
   resolution based on `accepted_at`, `filing_date`, then `accession_number`.
3. Added user-facing ingestion CLI and E2E ingestion tests (fixture + optional
   live SEC smoke), and standardized local PostgreSQL provisioning via
   Docker Compose.

Exit criteria:
1. [x] Upserts are deterministic and tested.
2. [x] Restated filings do not create ambiguous duplicates.
3. [x] Basic query layer returns clean metric history.

### Phase 3 (Week 2): Scale to Universe Subset

Goal: move from one ticker to a broader ticker set with robust batch execution controls.

Status: Completed on February 10, 2026.
Implementation checklist: [x] Completed provider abstraction, failure-isolated batch ingest,
coverage reporting, run-scoped logging, and acceptance evidence workflow.

Delivered scope notes:
1. Added primary + fallback constituent providers with normalization and SEC-bound
   retry/throttle behavior.
2. Added sequential batch ingestion orchestration with typed failure categories,
   per-ticker isolation, strict preflight skip categories (`skipped` status with
   explicit reason), idempotent rerun coverage, and parser-stage telemetry.
3. Added run-scoped file logging artifacts (`batch_<run_id>.jsonl`,
   `batch_<run_id>.summary.log`) for operational debugging and audit trails.
4. Added versioned batch report contract model/schema and live acceptance
   evidence command for representative subset runs (50-100 tickers).

Exit criteria:
1. [x] Batch job completes against a representative subset (for example, 50-100 tickers).
2. [x] Failures are isolated and reruns are idempotent.
3. [x] Parse coverage report shows mapping hit-rate for target metrics.

### Phase 4 (Week 3): Dashboard for Exploration

Goal: provide an exploratory Streamlit view over curated metric data.

Exit criteria:
1. Ticker and metric selection works from DB-backed data.
2. Time-series trend chart and table render from parameterized queries.
3. No hardcoded credentials or inline SQL interpolation.

## 9. Implementation Notes

### 9.1 Constituent Retrieval

Use a provider interface:
1. `ConstituentProvider.get_constituents() -> list[Constituent]`
2. Implement one primary source and one fallback source.
3. Normalize ticker, name, and source timestamp before ingesting.

### 9.2 Downloader

1. Load SEC identity from config at startup.
2. Enforce throttle and retry policy in one client wrapper.
3. Persist raw files under `cik/accession_number` paths for traceability.

### 9.3 Offline Regression Data Strategy

1. Capture live filing payloads into local ignored sample storage
   (`data/samples/sec_filings/`).
2. Export deterministic committed fixtures for offline integration/regression
   coverage.
3. Keep live SEC tests environment-gated while preserving deterministic default
   test runs.

### 9.4 Dashboard Querying

1. Use parameterized SQLAlchemy statements.
2. Keep data access in a small repository/query module, not inline in UI callbacks.

## 10. Documentation Deliverables (Feasibility Stage)

1. `README.md`: quick start, prerequisites, and local run commands.
2. `ARCHITECTURE.md`: component overview and data flow.
3. `CONTRIBUTING.md`: setup, coding rules, and test/lint commands.
4. `docs/adr/`: short architecture decision records for major choices.
