"""Deterministic end-to-end Phase 3 batch ingest test using fixture payloads."""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

from sqlalchemy import create_engine

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.domain.constituents import Constituent
from sec_scraper.domain.filings import FilingRef
from sec_scraper.pipeline.batch_ingest import run_batch_ingest
from sec_scraper.storage import Base, create_session_factory
from sec_scraper.storage.repositories import MetricQueryRepository


class _FixtureConstituentProvider:
    def get_constituents(self) -> list[Constituent]:
        return [
            Constituent("AAPL", "0000320193", "Apple Inc.", source="fixture"),
            Constituent("MSFT", "0000789019", "Microsoft Corporation", source="fixture"),
        ]


class _ReplayCollector:
    def __init__(self, payloads_by_ticker: dict[str, dict[str, object]]) -> None:
        self._payloads_by_ticker = payloads_by_ticker
        self._by_accession: dict[str, dict[str, object]] = {}

    def get_latest_annual_filing(self, ticker: str) -> FilingRef:
        payload = self._payloads_by_ticker[ticker]
        filing_obj = payload["filing"]
        assert isinstance(filing_obj, dict)
        filing_ref = FilingRef(
            ticker=ticker,
            cik=str(filing_obj["cik"]),
            accession_number=str(filing_obj["accession_number"]),
            form_type="10-K",
            filing_date=date.fromisoformat(str(filing_obj["filing_date"])),
            report_period_end=date.fromisoformat(str(filing_obj["report_period_end"])),
            accepted_at=None,
        )
        self._by_accession[filing_ref.accession_number] = payload
        return filing_ref

    def download_filing_xbrl(self, filing: FilingRef) -> dict[str, object]:
        return self._by_accession[filing.accession_number]


def test_phase3_batch_fixture_e2e(tmp_path: Path) -> None:
    """Fixture-backed batch run should ingest multiple tickers and expose query rows."""

    base_payload = json.loads(
        Path("tests/fixtures/aapl_latest_10k_live_snapshot.json").read_text(encoding="utf-8")
    )
    assert isinstance(base_payload, dict)
    payloads_by_ticker = {
        "AAPL": _clone_payload(
            payload=base_payload,
            ticker="AAPL",
            cik="0000320193",
            accession_number="0000320193-24-000123",
        ),
        "MSFT": _clone_payload(
            payload=base_payload,
            ticker="MSFT",
            cik="0000789019",
            accession_number="0000789019-24-000456",
        ),
    }

    provider = _FixtureConstituentProvider()
    collector = _ReplayCollector(payloads_by_ticker)
    raw_store = RawArtifactStore(raw_data_dir=tmp_path / "raw")

    engine = create_engine(f"sqlite:///{tmp_path / 'phase3_e2e.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    try:
        summary = run_batch_ingest(
            constituent_provider=provider,
            collector=collector,
            raw_store=raw_store,
            session_factory=session_factory,
            max_tickers=2,
        )
        first_success = next(row for row in summary.results if row.status == "success")
        with session_factory() as session:
            rows = MetricQueryRepository(session).get_latest_metrics_for_periods(
                company_cik=first_success.company_cik or ""
            )
    finally:
        engine.dispose()

    assert summary.success_count == 2
    assert summary.failure_count == 0
    assert summary.metric_coverage["revenue"].hit_rate == 1.0
    assert summary.metric_coverage["net_income"].hit_rate == 1.0
    assert rows


def _clone_payload(
    *,
    payload: dict[str, object],
    ticker: str,
    cik: str,
    accession_number: str,
) -> dict[str, object]:
    cloned = copy.deepcopy(payload)
    filing = cloned["filing"]
    assert isinstance(filing, dict)
    filing["ticker"] = ticker
    filing["cik"] = cik
    filing["accession_number"] = accession_number
    return cloned
