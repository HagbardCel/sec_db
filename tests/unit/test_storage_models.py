"""Unit tests for SQLAlchemy storage models."""

from __future__ import annotations

from sqlalchemy import create_engine, inspect

from sec_scraper.storage import Base
from sec_scraper.storage.models import FinancialFact


def test_metadata_creates_core_tables() -> None:
    """Core Phase 0 tables should be creatable from metadata."""

    engine = create_engine("sqlite:///:memory:")
    Base.metadata.create_all(engine)

    inspector = inspect(engine)
    assert set(inspector.get_table_names()) == {"companies", "filings", "financial_facts"}
    engine.dispose()


def test_financial_fact_idempotent_constraint_exists() -> None:
    """Facts table must expose the idempotency uniqueness contract."""

    constraint_names = {
        constraint.name
        for constraint in FinancialFact.__table__.constraints
        if constraint.name is not None
    }
    assert "uq_financial_facts_idempotent" in constraint_names
