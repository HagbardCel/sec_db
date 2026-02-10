.PHONY: help sync format lint typecheck test check

help:
	@echo "Available targets:"
	@echo "  make sync       - Sync dependencies"
	@echo "  make format     - Format code with ruff"
	@echo "  make lint       - Lint code with ruff"
	@echo "  make typecheck  - Run mypy on src/"
	@echo "  make test       - Run pytest"
	@echo "  make check      - Run format, lint, typecheck, and test"

sync:
	uv sync --all-groups

format:
	uv run ruff format .

lint:
	uv run ruff check .

typecheck:
	uv run mypy src

test:
	uv run pytest

check: format lint typecheck test
