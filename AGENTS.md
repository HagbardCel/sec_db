# AGENTS.md

Guidance for Codex and contributors working in this repository.

## Mission

Build a clean, lean, maintainable SEC scraper codebase focused on feasibility.
Optimize for correctness, simplicity, and testability.

## Architecture Boundaries

- `src/sec_scraper/config`: configuration and typed settings only.
- `src/sec_scraper/domain`: pure domain models and interfaces.
- `src/sec_scraper/collectors`: external data source access (SEC, constituents).
- `src/sec_scraper/parsers`: parsing and normalization logic.
- `src/sec_scraper/storage`: persistence models/repositories/migrations.
- `src/sec_scraper/pipeline`: orchestration glue code.
- `src/sec_scraper/dashboard`: UI and read-only query interactions.

Do not mix responsibilities across layers.

## Engineering Standards

1. Use type hints on all public functions/methods.
2. Validate I/O boundaries (HTTP payloads, parser outputs, DB-bound records).
3. Use structured logging; avoid `print()` in app modules.
4. Use parameterized SQLAlchemy queries only (no f-string SQL).
5. Keep functions small and side effects explicit.
6. No hardcoded credentials or secrets.
7. Update docs when behavior or architecture changes.
8. Where sensible, follow a test-driven development approach.

## Quality Gates

Run these before finalizing changes:

```bash
uv sync --all-groups
make check
```

## Testing Expectations

- Add/adjust unit tests for changed logic.
- Add integration tests for DB behavior and idempotency-sensitive flows.
- Every bug fix must include at least one regression test.

## Change Workflow

1. Read relevant plan/docs before editing.
2. Implement minimal, coherent changes.
3. Keep diffs focused; avoid unrelated refactors.
4. Report assumptions and constraints clearly in final notes.
