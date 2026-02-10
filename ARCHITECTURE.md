# Architecture

## Overview

The SEC Scraper is organized as a layered Python application:

- `config`: typed runtime configuration.
- `collectors`: external source retrieval (SEC filings, constituents).
- `parsers`: normalization from raw filings to internal metrics.
- `storage`: SQLAlchemy models and repository-facing persistence concerns.
- `pipeline`: orchestration entrypoints and batch workflows.
- `dashboard`: read-only query and visualization layer.

Primary flow for feasibility phase:

1. Fetch filing metadata/content from SEC.
2. Persist raw files under stable keys (`cik/accession_number`).
3. Parse metrics into normalized facts.
4. Persist normalized facts with idempotent constraints.
5. Query curated facts in Streamlit.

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
`accession_number` values. Selection of the "latest" value is a query concern,
usually by choosing the row tied to the filing with the most recent
`filing_date` (or `accepted_at`) for each `(company, metric, period_end)` key.

### Migration Policy

- All schema changes must go through Alembic migrations.
- Do not change schema directly in databases outside migrations.
- Model change + migration + doc update must be delivered together.
