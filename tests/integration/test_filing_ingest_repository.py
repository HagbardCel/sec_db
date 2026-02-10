"""Integration tests for Phase 2 ingest persistence behavior."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from sec_scraper.parsers.metric_parser import parse_canonical_metrics
from sec_scraper.pipeline.ingest import ingest_parsed_facts
from sec_scraper.storage.models import Company, Filing, FinancialFact


def test_ingest_parsed_facts_persists_company_filing_and_facts(
    integration_session_factory: sessionmaker[Session],
) -> None:
    """Ingest should write one company, one filing, and parsed financial facts."""

    payload = _build_payload(
        accession_number="0000320193-24-000123",
        filing_date="2024-11-01",
        accepted_at="2024-11-01T12:00:00+00:00",
        revenue="391035000000",
        net_income="93736000000",
    )
    metrics = parse_canonical_metrics(payload=payload)

    result = ingest_parsed_facts(
        payload=payload,
        metrics=metrics,
        source_path=Path("data/raw/0000320193/0000320193-24-000123/facts.json"),
        session_factory=integration_session_factory,
    )

    assert result.company_cik == "0000320193"
    assert result.accession_number == "0000320193-24-000123"
    assert result.fact_count == 2

    with integration_session_factory() as session:
        company_count = session.scalar(select(func.count()).select_from(Company))
        filing_count = session.scalar(select(func.count()).select_from(Filing))
        fact_count = session.scalar(select(func.count()).select_from(FinancialFact))
        assert company_count == 1
        assert filing_count == 1
        assert fact_count == 2

        company = session.scalar(select(Company).where(Company.cik == "0000320193"))
        assert company is not None
        assert company.name == "Apple Inc."
        filing = session.scalar(
            select(Filing).where(Filing.accession_number == result.accession_number)
        )
        assert filing is not None
        assert filing.source_path == "data/raw/0000320193/0000320193-24-000123/facts.json"
        revenue_fact = session.scalar(
            select(FinancialFact).where(
                FinancialFact.accession_number == result.accession_number,
                FinancialFact.metric == "revenue",
            )
        )
        assert revenue_fact is not None
        assert revenue_fact.decimals == -6
        assert revenue_fact.fiscal_year == 2024
        assert revenue_fact.fiscal_period == "FY"


def test_reingest_same_accession_replaces_fact_rows_deterministically(
    integration_session_factory: sessionmaker[Session],
) -> None:
    """Re-ingesting the same accession should replace existing facts, not duplicate them."""

    payload = _build_payload(
        accession_number="0000320193-24-000124",
        filing_date="2024-11-01",
        accepted_at="2024-11-01T12:00:00+00:00",
        revenue="391035000000",
        net_income="93736000000",
    )
    ingest_parsed_facts(
        payload=payload,
        metrics=parse_canonical_metrics(payload=payload),
        source_path=Path("data/raw/0000320193/0000320193-24-000124/facts.json"),
        session_factory=integration_session_factory,
    )

    changed_payload = _build_payload(
        accession_number="0000320193-24-000124",
        filing_date="2024-11-01",
        accepted_at="2024-11-01T12:00:00+00:00",
        revenue="400000000000",
        net_income="93736000000",
    )
    ingest_parsed_facts(
        payload=changed_payload,
        metrics=parse_canonical_metrics(payload=changed_payload),
        source_path=Path("data/raw/0000320193/0000320193-24-000124/facts.json"),
        session_factory=integration_session_factory,
    )

    with integration_session_factory() as session:
        fact_count = session.scalar(
            select(func.count())
            .select_from(FinancialFact)
            .where(FinancialFact.accession_number == "0000320193-24-000124")
        )
        assert fact_count == 2

        revenue_value = session.scalar(
            select(FinancialFact.value).where(
                FinancialFact.accession_number == "0000320193-24-000124",
                FinancialFact.metric == "revenue",
            )
        )
        assert revenue_value == Decimal("400000000000")


def _build_payload(
    *,
    accession_number: str,
    filing_date: str,
    accepted_at: str | None,
    revenue: str,
    net_income: str,
) -> dict[str, object]:
    report_period_end = "2024-09-28"
    return {
        "filing": {
            "ticker": "AAPL",
            "cik": "0000320193",
            "name": "Apple Inc.",
            "accession_number": accession_number,
            "form_type": "10-K",
            "filing_date": filing_date,
            "report_period_end": report_period_end,
            "accepted_at": accepted_at,
        },
        "facts": [
            {
                "concept": "us-gaap:Revenues",
                "numeric_value": revenue,
                "value": revenue,
                "unit": "USD",
                "period_start": "2023-10-01",
                "period_end": report_period_end,
                "context_id": "ctx_revenue",
                "decimals": -6,
                "fiscal_year": date.fromisoformat(report_period_end).year,
                "fiscal_period": "FY",
            },
            {
                "concept": "us-gaap:NetIncomeLoss",
                "numeric_value": net_income,
                "value": net_income,
                "unit": "USD",
                "period_start": "2023-10-01",
                "period_end": report_period_end,
                "context_id": "ctx_net_income",
                "decimals": -6,
                "fiscal_year": date.fromisoformat(report_period_end).year,
                "fiscal_period": "FY",
            },
        ],
    }
