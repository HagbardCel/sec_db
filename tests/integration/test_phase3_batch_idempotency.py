"""Integration test for Phase 3 batch ingest idempotent reruns."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from sqlalchemy import create_engine, func, select

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.domain.constituents import Constituent
from sec_scraper.domain.filings import FilingRef
from sec_scraper.pipeline.batch_ingest import run_batch_ingest
from sec_scraper.storage import Base, create_session_factory
from sec_scraper.storage.models import Company, Filing, FinancialFact


class _SingleConstituentProvider:
    def get_constituents(self) -> list[Constituent]:
        return [Constituent("AAPL", "0000320193", "Apple Inc.", source="fixture")]


class _SingleTickerCollector:
    def __init__(self, payload: dict[str, object]) -> None:
        self._payload = payload

    def get_latest_annual_filing(self, ticker: str) -> FilingRef:
        filing = self._payload["filing"]
        assert isinstance(filing, dict)
        return FilingRef(
            ticker=ticker,
            cik=str(filing["cik"]),
            accession_number=str(filing["accession_number"]),
            form_type="10-K",
            filing_date=date.fromisoformat(str(filing["filing_date"])),
            report_period_end=date.fromisoformat(str(filing["report_period_end"])),
            accepted_at=None,
        )

    def download_filing_xbrl(self, filing: FilingRef) -> dict[str, object]:
        return self._payload


def test_batch_ingest_rerun_is_idempotent(tmp_path: Path) -> None:
    """Re-running the same ticker batch should not duplicate DB rows."""

    payload = {
        "filing": {
            "ticker": "AAPL",
            "cik": "0000320193",
            "accession_number": "0000320193-24-000123",
            "form_type": "10-K",
            "filing_date": "2024-12-31",
            "report_period_end": "2024-12-31",
            "accepted_at": "2025-01-15T12:00:00Z",
            "name": "Apple Inc.",
        },
        "facts": [
            {
                "concept": "us-gaap:Revenues",
                "numeric_value": "1000",
                "unit": "USD",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "context_id": "ctx_revenue",
                "decimals": 0,
            },
            {
                "concept": "us-gaap:NetIncomeLoss",
                "numeric_value": "300",
                "unit": "USD",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "context_id": "ctx_net_income",
                "decimals": 0,
            },
        ],
    }

    engine = create_engine(f"sqlite:///{tmp_path / 'phase3_idempotency.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    provider = _SingleConstituentProvider()
    collector = _SingleTickerCollector(payload)
    raw_store = RawArtifactStore(raw_data_dir=tmp_path / "raw")

    try:
        first = run_batch_ingest(
            constituent_provider=provider,
            collector=collector,
            raw_store=raw_store,
            session_factory=session_factory,
            max_tickers=1,
        )
        second = run_batch_ingest(
            constituent_provider=provider,
            collector=collector,
            raw_store=raw_store,
            session_factory=session_factory,
            max_tickers=1,
        )

        with session_factory() as session:
            company_count = session.execute(select(func.count(Company.cik))).scalar_one()
            filing_count = session.execute(select(func.count(Filing.id))).scalar_one()
            fact_count = session.execute(select(func.count(FinancialFact.id))).scalar_one()
    finally:
        engine.dispose()

    assert first.success_count == 1
    assert second.success_count == 1
    assert company_count == 1
    assert filing_count == 1
    assert fact_count == 2
