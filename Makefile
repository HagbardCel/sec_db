.PHONY: help sync format lint typecheck test check db-upgrade db-downgrade db-revision capture-fixture

LINT_PATHS=src tests scripts

help:
	@echo "Available targets:"
	@echo "  make sync       - Sync dependencies"
	@echo "  make format     - Format code with ruff ($(LINT_PATHS))"
	@echo "  make lint       - Lint code with ruff ($(LINT_PATHS))"
	@echo "  make typecheck  - Run mypy on src/"
	@echo "  make test       - Run pytest"
	@echo "  make db-upgrade - Apply Alembic migrations to head"
	@echo "  make db-downgrade - Revert one Alembic migration"
	@echo "  make db-revision MSG='message' - Create an Alembic autogen revision"
	@echo "  make capture-fixture - Capture latest AAPL filing and refresh offline fixture+manifest"
	@echo "  make check      - Run format, lint, typecheck, and test"

sync:
	uv sync --all-groups

format:
	uv run ruff format $(LINT_PATHS)

lint:
	uv run ruff check $(LINT_PATHS)

typecheck:
	uv run mypy src

test:
	uv run pytest

check: format lint typecheck test

db-upgrade:
	uv run alembic upgrade head

db-downgrade:
	uv run alembic downgrade -1

db-revision:
	@if [ -z "$(MSG)" ]; then echo "Usage: make db-revision MSG='your message'"; exit 1; fi
	uv run alembic revision --autogenerate -m "$(MSG)"

capture-fixture:
	uv run python scripts/capture_live_filing_fixture.py --ticker AAPL
