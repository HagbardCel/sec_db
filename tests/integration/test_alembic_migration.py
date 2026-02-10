"""Integration tests for Alembic migration setup."""

from __future__ import annotations

from pathlib import Path

import pytest
from sqlalchemy import create_engine, inspect

command = pytest.importorskip("alembic.command")
config_mod = pytest.importorskip("alembic.config")
pytestmark = pytest.mark.filterwarnings("ignore:unclosed database:ResourceWarning")


def test_alembic_upgrade_head_creates_core_tables(tmp_path: Path) -> None:
    """Applying the initial migration should create core schema tables."""

    db_path = tmp_path / "migration_test.sqlite"
    cfg = config_mod.Config("alembic.ini")
    cfg.set_main_option("script_location", "alembic")
    cfg.set_main_option("sqlalchemy.url", f"sqlite:///{db_path}")

    command.upgrade(cfg, "head")

    engine = create_engine(f"sqlite:///{db_path}")
    inspector = inspect(engine)
    table_names = set(inspector.get_table_names())
    engine.dispose()

    assert {"companies", "filings", "financial_facts", "alembic_version"}.issubset(table_names)
