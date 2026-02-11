.PHONY: help sync format lint typecheck test check db-up db-down db-logs db-reset db-wait db-init db-upgrade db-downgrade db-revision capture-fixture ingest-fixture ingest-live ingest-batch ingest-batch-live-smoke phase3-acceptance-live dashboard

LINT_PATHS=src tests scripts
DB_SERVICE=db
DB_USER=user
DB_NAME=sec_db

help:
	@echo "Available targets:"
	@echo "  make sync       - Sync dependencies"
	@echo "  make format     - Format code with ruff ($(LINT_PATHS))"
	@echo "  make lint       - Lint code with ruff ($(LINT_PATHS))"
	@echo "  make typecheck  - Run mypy on src/"
	@echo "  make test       - Run pytest"
	@echo "  make db-up      - Start PostgreSQL container with Docker Compose"
	@echo "  make db-down    - Stop Docker Compose services"
	@echo "  make db-logs    - Tail PostgreSQL container logs"
	@echo "  make db-reset   - Stop services and remove DB volume data (destructive)"
	@echo "  make db-wait    - Wait until PostgreSQL is ready to accept connections"
	@echo "  make db-init    - Start DB, wait for readiness, and apply migrations"
	@echo "  make db-upgrade - Apply Alembic migrations to head"
	@echo "  make db-downgrade - Revert one Alembic migration"
	@echo "  make db-revision MSG='message' - Create an Alembic autogen revision"
	@echo "  make capture-fixture - Capture latest AAPL filing and refresh offline fixture+manifest"
	@echo "  make ingest-fixture - Run Phase 2 fixture-based ingest and query summary"
	@echo "  make ingest-live - Run Phase 2 live SEC ingest and query summary"
	@echo "  make ingest-batch - Run Phase 3 sequential batch ingest with fallback provider"
	@echo "  make ingest-batch-live-smoke - Run optional Phase 3 live batch ingest smoke (limit=3)"
	@echo "  make phase3-acceptance-live - Run live Phase 3 acceptance evidence batch (50-100 tickers)"
	@echo "  make dashboard  - Run the Phase 4 Streamlit exploration dashboard"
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

db-up:
	docker compose up -d $(DB_SERVICE)

db-down:
	docker compose down

db-logs:
	docker compose logs -f $(DB_SERVICE)

db-reset:
	docker compose down -v

db-wait:
	@echo "Waiting for PostgreSQL to become ready..."
	@until docker compose exec -T $(DB_SERVICE) pg_isready -U $(DB_USER) -d $(DB_NAME) > /dev/null 2>&1; do \
		sleep 1; \
	done
	@echo "PostgreSQL is ready."

db-init: db-up db-wait db-upgrade

db-upgrade:
	uv run alembic upgrade head

db-downgrade:
	uv run alembic downgrade -1

db-revision:
	@if [ -z "$(MSG)" ]; then echo "Usage: make db-revision MSG='your message'"; exit 1; fi
	uv run alembic revision --autogenerate -m "$(MSG)"

capture-fixture:
	uv run python scripts/capture_live_filing_fixture.py --ticker AAPL

ingest-fixture:
	uv run python scripts/run_ingest.py --mode fixture

ingest-live:
	uv run python scripts/run_ingest.py --mode live --ticker AAPL

ingest-batch:
	uv run python scripts/run_batch_ingest.py --provider fallback

ingest-batch-live-smoke:
	SEC_SCRAPER_RUN_LIVE_SEC=1 uv run python scripts/run_batch_ingest.py --provider fallback --limit 3

phase3-acceptance-live:
	SEC_SCRAPER_RUN_LIVE_SEC=1 uv run python scripts/run_phase3_acceptance_live.py --provider sec --limit 50

dashboard:
	uv run streamlit run src/sec_scraper/dashboard/app.py
