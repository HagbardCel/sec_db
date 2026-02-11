"""Unit tests for read-side metric query helpers."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from sec_scraper.storage import Base, create_session_factory
from sec_scraper.storage.models import Company, Filing, FinancialFact
from sec_scraper.storage.repositories import MetricQueryRepository


def test_list_companies_with_metric_data_returns_distinct_sorted_rows(tmp_path: Path) -> None:
    """Companies without facts should be excluded from selector options."""

    session_factory, engine = _build_session_factory(tmp_path=tmp_path)
    try:
        _seed_company_metric_rows(session_factory=session_factory)
        with session_factory() as session:
            rows = MetricQueryRepository(session).list_companies_with_metric_data()
    finally:
        engine.dispose()

    assert [row.ticker for row in rows] == ["AAPL", "MSFT"]
    assert [row.cik for row in rows] == ["0000320193", "0000789019"]


def test_list_available_metrics_for_company_filters_and_sorts(tmp_path: Path) -> None:
    """Metric options should return canonical names only in alphabetical order."""

    session_factory, engine = _build_session_factory(tmp_path=tmp_path)
    try:
        _seed_company_metric_rows(session_factory=session_factory)
        with session_factory() as session:
            rows = MetricQueryRepository(session).list_available_metrics_for_company("0000320193")
    finally:
        engine.dispose()

    assert rows == ["net_income", "revenue"]


def _build_session_factory(tmp_path: Path) -> tuple[sessionmaker[Session], Engine]:
    engine = create_engine(f"sqlite:///{tmp_path / 'metric_query_repository.sqlite'}")
    Base.metadata.create_all(engine)
    return create_session_factory(engine), engine


def _seed_company_metric_rows(*, session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        session.add_all(
            [
                Company(cik="0000320193", ticker="AAPL", name="Apple Inc."),
                Company(cik="0000789019", ticker="MSFT", name="Microsoft Corporation"),
                Company(cik="0001652044", ticker="GOOGL", name="Alphabet Inc."),
            ]
        )
        session.flush()

        filing_aapl = Filing(
            company_cik="0000320193",
            accession_number="0000320193-24-000123",
            form_type="10-K",
            filing_date=date(2024, 11, 1),
            accepted_at=datetime(2024, 11, 1, 13, 0, 0),
            report_period_end=date(2024, 9, 28),
            source_path="data/raw/0000320193/0000320193-24-000123/facts.json",
        )
        filing_msft = Filing(
            company_cik="0000789019",
            accession_number="0000789019-24-000456",
            form_type="10-K",
            filing_date=date(2024, 11, 5),
            accepted_at=datetime(2024, 11, 5, 13, 0, 0),
            report_period_end=date(2024, 6, 30),
            source_path="data/raw/0000789019/0000789019-24-000456/facts.json",
        )
        session.add_all([filing_aapl, filing_msft])
        session.flush()

        session.add_all(
            [
                FinancialFact(
                    filing_id=filing_aapl.id,
                    company_cik="0000320193",
                    accession_number=filing_aapl.accession_number,
                    period_start=date(2023, 10, 1),
                    period_end=date(2024, 9, 28),
                    fiscal_year=2024,
                    fiscal_period="FY",
                    metric="revenue",
                    value=Decimal("391035000000"),
                    unit="USD",
                    decimals=-6,
                    context_id="ctx_revenue",
                ),
                FinancialFact(
                    filing_id=filing_aapl.id,
                    company_cik="0000320193",
                    accession_number=filing_aapl.accession_number,
                    period_start=date(2023, 10, 1),
                    period_end=date(2024, 9, 28),
                    fiscal_year=2024,
                    fiscal_period="FY",
                    metric="net_income",
                    value=Decimal("93736000000"),
                    unit="USD",
                    decimals=-6,
                    context_id="ctx_net_income",
                ),
                FinancialFact(
                    filing_id=filing_aapl.id,
                    company_cik="0000320193",
                    accession_number=filing_aapl.accession_number,
                    period_start=date(2023, 10, 1),
                    period_end=date(2024, 9, 28),
                    fiscal_year=2024,
                    fiscal_period="FY",
                    metric="gross_profit",
                    value=Decimal("180683000000"),
                    unit="USD",
                    decimals=-6,
                    context_id="ctx_non_canonical",
                ),
                FinancialFact(
                    filing_id=filing_msft.id,
                    company_cik="0000789019",
                    accession_number=filing_msft.accession_number,
                    period_start=date(2023, 7, 1),
                    period_end=date(2024, 6, 30),
                    fiscal_year=2024,
                    fiscal_period="FY",
                    metric="revenue",
                    value=Decimal("245122000000"),
                    unit="USD",
                    decimals=-6,
                    context_id="ctx_revenue",
                ),
            ]
        )
        session.commit()
