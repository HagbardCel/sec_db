"""Integration tests for latest-wins metric query behavior."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from sec_scraper.parsers.metric_parser import parse_canonical_metrics
from sec_scraper.pipeline.ingest import ingest_parsed_facts
from sec_scraper.storage.repositories import MetricQueryRepository


def test_metric_history_prefers_latest_accepted_timestamp(
    integration_session_factory: sessionmaker[Session],
) -> None:
    """Latest-wins should prioritize accepted_at over filing_date."""

    original_payload = _build_revenue_payload(
        accession_number="0000320193-25-000001",
        filing_date="2025-02-05",
        accepted_at="2025-02-05T09:00:00+00:00",
        revenue="410000000000",
    )
    amended_payload = _build_revenue_payload(
        accession_number="0000320193-25-000002",
        filing_date="2025-02-04",
        accepted_at="2025-02-06T12:00:00+00:00",
        revenue="420000000000",
    )

    ingest_parsed_facts(
        payload=original_payload,
        metrics=parse_canonical_metrics(payload=original_payload),
        source_path=Path("data/raw/0000320193/0000320193-25-000001/facts.json"),
        session_factory=integration_session_factory,
    )
    ingest_parsed_facts(
        payload=amended_payload,
        metrics=parse_canonical_metrics(payload=amended_payload),
        source_path=Path("data/raw/0000320193/0000320193-25-000002/facts.json"),
        session_factory=integration_session_factory,
    )

    with integration_session_factory() as session:
        repo = MetricQueryRepository(session)
        rows = repo.get_metric_history(company_cik="0000320193", metric="revenue")

    assert len(rows) == 1
    assert rows[0].accession_number == "0000320193-25-000002"
    assert rows[0].value == Decimal("420000000000")


def test_metric_history_falls_back_to_filing_date_then_accession_when_accepted_missing(
    integration_session_factory: sessionmaker[Session],
) -> None:
    """When accepted_at is null, ordering should use filing_date then accession_number."""

    older_payload = _build_revenue_payload(
        accession_number="0000320193-25-000101",
        filing_date="2025-03-01",
        accepted_at=None,
        revenue="500000000000",
    )
    newer_payload = _build_revenue_payload(
        accession_number="0000320193-25-000102",
        filing_date="2025-03-03",
        accepted_at=None,
        revenue="510000000000",
    )
    tie_break_payload = _build_revenue_payload(
        accession_number="0000320193-25-000103",
        filing_date="2025-03-03",
        accepted_at=None,
        revenue="520000000000",
    )

    ingest_parsed_facts(
        payload=older_payload,
        metrics=parse_canonical_metrics(payload=older_payload),
        source_path=Path("data/raw/0000320193/0000320193-25-000101/facts.json"),
        session_factory=integration_session_factory,
    )
    ingest_parsed_facts(
        payload=newer_payload,
        metrics=parse_canonical_metrics(payload=newer_payload),
        source_path=Path("data/raw/0000320193/0000320193-25-000102/facts.json"),
        session_factory=integration_session_factory,
    )
    ingest_parsed_facts(
        payload=tie_break_payload,
        metrics=parse_canonical_metrics(payload=tie_break_payload),
        source_path=Path("data/raw/0000320193/0000320193-25-000103/facts.json"),
        session_factory=integration_session_factory,
    )

    with integration_session_factory() as session:
        repo = MetricQueryRepository(session)
        rows = repo.get_metric_history(company_cik="0000320193", metric="revenue")

    assert len(rows) == 1
    assert rows[0].accession_number == "0000320193-25-000103"
    assert rows[0].value == Decimal("520000000000")


def _build_revenue_payload(
    *,
    accession_number: str,
    filing_date: str,
    accepted_at: str | None,
    revenue: str,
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
                "fiscal_year": 2024,
                "fiscal_period": "FY",
            }
        ],
    }
