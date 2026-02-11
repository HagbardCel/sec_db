"""Unit tests for Phase 3 batch ingestion orchestration."""

from __future__ import annotations

from datetime import date
from pathlib import Path

from sqlalchemy import create_engine

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.domain.constituents import Constituent
from sec_scraper.domain.filings import FilingRef
from sec_scraper.pipeline.batch_ingest import run_batch_ingest, summarize_failure_codes
from sec_scraper.storage import Base, create_session_factory


class _StaticConstituentProvider:
    def __init__(self, rows: list[Constituent]) -> None:
        self._rows = rows

    def get_constituents(self) -> list[Constituent]:
        return self._rows


class _StubCollector:
    def __init__(
        self, payloads_by_ticker: dict[str, dict[str, object]], failing_tickers: set[str]
    ) -> None:
        self._payloads_by_ticker = payloads_by_ticker
        self._failing_tickers = failing_tickers
        self._by_accession: dict[str, dict[str, object]] = {}

    def get_latest_annual_filing(self, ticker: str) -> FilingRef:
        if ticker in self._failing_tickers:
            raise RuntimeError(f"Ticker unavailable: {ticker}")
        payload = self._payloads_by_ticker[ticker]
        filing = payload["filing"]
        assert isinstance(filing, dict)
        filing_ref = FilingRef(
            ticker=ticker,
            cik=str(filing["cik"]),
            accession_number=str(filing["accession_number"]),
            form_type="10-K",
            filing_date=date.fromisoformat(str(filing["filing_date"])),
            report_period_end=date.fromisoformat(str(filing["report_period_end"])),
            accepted_at=None,
        )
        self._by_accession[filing_ref.accession_number] = payload
        return filing_ref

    def download_filing_xbrl(self, filing: FilingRef) -> dict[str, object]:
        return self._by_accession[filing.accession_number]


def test_batch_ingest_isolates_failures_and_tracks_coverage(tmp_path: Path) -> None:
    """Batch run should continue after one ticker failure and report coverage."""

    provider = _StaticConstituentProvider(
        [
            Constituent("AAPL", "0000320193", "Apple Inc.", source="fixture"),
            Constituent("FAIL", "0000000000", "Fail Co", source="fixture"),
            Constituent("MSFT", "0000789019", "Microsoft Corporation", source="fixture"),
        ]
    )
    collector = _StubCollector(
        payloads_by_ticker={
            "AAPL": _build_payload("AAPL", "0000320193", "0000320193-24-000123"),
            "MSFT": _build_payload("MSFT", "0000789019", "0000789019-24-000456"),
        },
        failing_tickers={"FAIL"},
    )

    engine = create_engine(f"sqlite:///{tmp_path / 'phase3_batch.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    raw_store = RawArtifactStore(raw_data_dir=tmp_path / "raw")

    try:
        summary = run_batch_ingest(
            constituent_provider=provider,
            collector=collector,
            raw_store=raw_store,
            session_factory=session_factory,
            max_tickers=10,
        )
    finally:
        engine.dispose()

    assert summary.ticker_count == 3
    assert summary.selected_count == 3
    assert summary.attempted_count == 3
    assert summary.skipped_count == 0
    assert summary.success_count == 2
    assert summary.failure_count == 1
    assert summary.metric_coverage["revenue"].filings_attempted == 2
    assert summary.metric_coverage["revenue"].filings_with_metric == 2
    assert summary.metric_coverage["net_income"].filings_attempted == 2
    assert summary.metric_coverage["net_income"].filings_with_metric == 2
    failed_rows = [row for row in summary.results if row.status == "failed"]
    assert len(failed_rows) == 1
    assert failed_rows[0].ticker == "FAIL"
    assert failed_rows[0].error_code == "filing_lookup_error"


def test_batch_ingest_applies_filter_and_limit(tmp_path: Path) -> None:
    """Ticker filters should constrain selected constituents before processing."""

    provider = _StaticConstituentProvider(
        [
            Constituent("AAPL", "0000320193", "Apple Inc.", source="fixture"),
            Constituent("MSFT", "0000789019", "Microsoft Corporation", source="fixture"),
            Constituent("NVDA", "0001045810", "NVIDIA Corporation", source="fixture"),
        ]
    )
    collector = _StubCollector(
        payloads_by_ticker={
            "AAPL": _build_payload("AAPL", "0000320193", "0000320193-24-000123"),
            "MSFT": _build_payload("MSFT", "0000789019", "0000789019-24-000456"),
            "NVDA": _build_payload("NVDA", "0001045810", "0001045810-24-000789"),
        },
        failing_tickers=set(),
    )

    engine = create_engine(f"sqlite:///{tmp_path / 'phase3_filter.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    raw_store = RawArtifactStore(raw_data_dir=tmp_path / "raw")

    try:
        summary = run_batch_ingest(
            constituent_provider=provider,
            collector=collector,
            raw_store=raw_store,
            session_factory=session_factory,
            max_tickers=1,
            tickers=["msft", "aapl"],
        )
    finally:
        engine.dispose()

    assert summary.ticker_count == 1
    assert summary.attempted_count == 1
    assert summary.skipped_count == 0
    assert summary.results[0].ticker == "AAPL"


def test_batch_ingest_classifies_parse_failures_and_counts_attempts(tmp_path: Path) -> None:
    """Invalid payload structure should classify as parse error after download."""

    provider = _StaticConstituentProvider(
        [Constituent("AAPL", "0000320193", "Apple Inc.", source="fixture")]
    )
    collector = _StubCollector(
        payloads_by_ticker={
            "AAPL": {
                "filing": {
                    "ticker": "AAPL",
                    "cik": "0000320193",
                    "accession_number": "0000320193-24-000123",
                    "form_type": "10-K",
                    "filing_date": "2024-12-31",
                    "report_period_end": "2024-12-31",
                },
                "facts": "invalid",
            }
        },
        failing_tickers=set(),
    )
    engine = create_engine(f"sqlite:///{tmp_path / 'phase3_parse_fail.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    raw_store = RawArtifactStore(raw_data_dir=tmp_path / "raw")

    try:
        summary = run_batch_ingest(
            constituent_provider=provider,
            collector=collector,
            raw_store=raw_store,
            session_factory=session_factory,
            max_tickers=1,
        )
    finally:
        engine.dispose()

    assert summary.ticker_count == 1
    assert summary.attempted_count == 1
    assert summary.failure_count == 1
    assert summary.results[0].error_code == "parse_error"
    assert summary.metric_coverage["revenue"].filings_attempted == 1
    assert summary.metric_coverage["revenue"].filings_with_metric == 0


def test_batch_ingest_classifies_download_failures(tmp_path: Path) -> None:
    """Collector download failures should map to download_error."""

    provider = _StaticConstituentProvider(
        [Constituent("AAPL", "0000320193", "Apple Inc.", source="fixture")]
    )

    class _DownloadFailCollector:
        def get_latest_annual_filing(self, ticker: str) -> FilingRef:
            return FilingRef(
                ticker=ticker,
                cik="0000320193",
                accession_number="0000320193-24-000123",
                form_type="10-K",
                filing_date=date(2024, 12, 31),
                report_period_end=date(2024, 12, 31),
                accepted_at=None,
            )

        def download_filing_xbrl(self, filing: FilingRef) -> dict[str, object]:
            raise RuntimeError("download failed")

    engine = create_engine(f"sqlite:///{tmp_path / 'phase3_download_fail.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    raw_store = RawArtifactStore(raw_data_dir=tmp_path / "raw")

    try:
        summary = run_batch_ingest(
            constituent_provider=provider,
            collector=_DownloadFailCollector(),
            raw_store=raw_store,
            session_factory=session_factory,
            max_tickers=1,
        )
    finally:
        engine.dispose()

    assert summary.failure_count == 1
    assert summary.results[0].error_code == "download_error"
    assert summarize_failure_codes(summary.results) == {"download_error": 1}


def test_batch_ingest_strict_skip_policy_reports_clear_skip_reasons(tmp_path: Path) -> None:
    """Strict skip mode should skip only deterministic preflight issues."""

    provider = _StaticConstituentProvider(
        [
            Constituent("AAPL", "0000320193", "Apple Inc.", source="fixture"),
            Constituent("AAPL", "0000320193", "Apple Inc. duplicate", source="fixture"),
            Constituent(" BAD", "0000123456", "Bad Ticker", source="fixture"),
            Constituent("MSFT", "not-a-cik", "Bad CIK", source="fixture"),
        ]
    )
    collector = _StubCollector(
        payloads_by_ticker={
            "AAPL": _build_payload("AAPL", "0000320193", "0000320193-24-000123"),
        },
        failing_tickers=set(),
    )

    engine = create_engine(f"sqlite:///{tmp_path / 'phase3_skip.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)
    raw_store = RawArtifactStore(raw_data_dir=tmp_path / "raw")

    try:
        summary = run_batch_ingest(
            constituent_provider=provider,
            collector=collector,
            raw_store=raw_store,
            session_factory=session_factory,
            max_tickers=4,
            tickers=["AAPL", "MISSING"],
            skip_policy="strict",
        )
    finally:
        engine.dispose()

    assert summary.ticker_count == 3
    assert summary.selected_count == 3
    assert summary.attempted_count == 1
    assert summary.skipped_count == 2
    skip_rows = [row for row in summary.results if row.status == "skipped"]
    assert {row.skip_reason for row in skip_rows} == {
        "duplicate_ticker",
        "requested_ticker_not_found",
    }


def _build_payload(ticker: str, cik: str, accession_number: str) -> dict[str, object]:
    return {
        "filing": {
            "ticker": ticker,
            "cik": cik,
            "accession_number": accession_number,
            "form_type": "10-K",
            "filing_date": "2024-12-31",
            "report_period_end": "2024-12-31",
            "accepted_at": "2025-01-15T12:00:00Z",
            "name": f"{ticker} Incorporated",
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
