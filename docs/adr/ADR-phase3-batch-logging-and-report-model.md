# ADR: Phase 3 Batch Logging and Report Model Unification

## Status

Accepted (February 10, 2026)

Updated (February 11, 2026): report contract v1.1 and strict skip semantics.

## Context

Phase 3 introduced universe-subset batch ingestion and required:

1. robust failure isolation and rerun idempotency,
2. parse coverage reporting,
3. practical operator diagnostics for live runs,
4. stable report contract for acceptance evidence.

Initial implementation used separate dataclass and schema models and only console
logging, making drift risk and run debugging harder.

## Decision

1. Use `domain.batch.BatchRunSummary` (Pydantic) as the single source of truth
   for batch report payload and JSON schema generation.
2. Keep `pipeline.batch_report_schema` as a thin compatibility wrapper.
3. Add typed per-ticker failure codes for batch result rows.
4. Emit run-scoped log files for each batch run:
   - `batch_<run_id>.jsonl` for full structured event telemetry
   - `batch_<run_id>.summary.log` for high-level operator summary.
5. Include parser-stage telemetry events (raw row counts, alias candidate
   counts, selected canonical rows, validation and ingest outcomes).
6. Extend batch report contract to v1.1 with explicit `selected_count`,
   `attempted_count`, and `skipped_count`.
7. Represent strict preflight skips explicitly as ticker results with
   `status=skipped` plus typed skip reasons.
8. Keep acceptance gating based on `attempted_count` and make all-skipped runs
   fail acceptance with a clear error.

## Consequences

### Positive

1. Single report contract avoids model/schema drift.
2. Faster debugging and post-run audits from file logs.
3. Acceptance evidence runs have reproducible machine-readable artifacts.
4. Failure reasons are easier to aggregate and monitor by code.
5. Skipped tickers are now explicit in both JSON report rows and summary logs.

### Tradeoffs

1. Batch pipeline carries additional logging/event metadata plumbing.
2. JSONL logs increase disk usage; mitigated with configurable rotation size.
3. Batch report consumers must handle schema v1.1 fields (legacy v1.0 payloads
   are still normalized/accepted by the validator).
