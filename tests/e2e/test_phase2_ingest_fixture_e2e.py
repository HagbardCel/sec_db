"""Deterministic end-to-end ingestion test using offline replay payload."""

from __future__ import annotations

import json
from datetime import date, datetime
from pathlib import Path

from sqlalchemy import create_engine

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.domain.filings import FilingRef
from sec_scraper.parsers.metric_parser import (
    parse_canonical_metrics,
    validate_metrics_against_payload,
)
from sec_scraper.pipeline.ingest import ingest_parsed_facts
from sec_scraper.storage import Base, create_session_factory
from sec_scraper.storage.repositories import MetricQueryRepository


class _ReplayCollector:
    """Replay collector serving filing metadata and payload from fixture."""

    def __init__(self, payload: dict[str, object]) -> None:
        filing_obj = payload.get("filing")
        if not isinstance(filing_obj, dict):
            raise ValueError("Fixture payload is missing filing metadata.")

        report_period_end = filing_obj.get("report_period_end")
        accepted_at = filing_obj.get("accepted_at")
        self._filing = FilingRef(
            ticker=str(filing_obj["ticker"]),
            cik=str(filing_obj["cik"]),
            accession_number=str(filing_obj["accession_number"]),
            form_type=str(filing_obj["form_type"]),
            filing_date=date.fromisoformat(str(filing_obj["filing_date"])),
            report_period_end=(
                date.fromisoformat(str(report_period_end))
                if isinstance(report_period_end, str)
                else None
            ),
            accepted_at=(
                datetime.fromisoformat(str(accepted_at).replace("Z", "+00:00"))
                if isinstance(accepted_at, str)
                else None
            ),
        )
        self._payload = payload
        self.fetch_calls = 0
        self.download_calls = 0

    def get_latest_10k(self, ticker: str) -> FilingRef:
        self.fetch_calls += 1
        assert ticker == self._filing.ticker
        return self._filing

    def download_filing_xbrl(self, filing: FilingRef) -> dict[str, object]:
        self.download_calls += 1
        assert filing.accession_number == self._filing.accession_number
        return self._payload


def test_fixture_fetch_parse_ingest_query_e2e(tmp_path: Path) -> None:
    """End-to-end ingestion should persist and resolve canonical metric history."""

    payload = json.loads(
        Path("tests/fixtures/aapl_latest_10k_live_snapshot.json").read_text(encoding="utf-8")
    )
    collector = _ReplayCollector(payload=payload)
    raw_store = RawArtifactStore(raw_data_dir=tmp_path / "raw")

    filing = collector.get_latest_10k(ticker="AAPL")
    downloaded_payload = collector.download_filing_xbrl(filing=filing)
    source_path = raw_store.save_filing_payload(filing=filing, payload=downloaded_payload)

    metrics = parse_canonical_metrics(payload=downloaded_payload)
    validate_metrics_against_payload(metrics=metrics, payload=downloaded_payload)

    engine = create_engine(f"sqlite:///{tmp_path / 'phase2_e2e.sqlite'}")
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    try:
        result = ingest_parsed_facts(
            payload=downloaded_payload,
            metrics=metrics,
            source_path=source_path,
            session_factory=session_factory,
        )

        with session_factory() as session:
            rows = MetricQueryRepository(session).get_latest_metrics_for_periods(
                company_cik=result.company_cik
            )
    finally:
        engine.dispose()

    assert collector.fetch_calls == 1
    assert collector.download_calls == 1
    assert source_path.exists()
    assert result.fact_count >= 2

    metric_names = {row.metric for row in rows}
    assert "revenue" in metric_names
    assert "net_income" in metric_names
