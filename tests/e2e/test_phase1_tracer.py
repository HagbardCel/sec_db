"""Deterministic end-to-end tracer test using offline replay collector."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.domain.filings import FilingRef
from sec_scraper.pipeline.tracer import run_aapl_tracer


class _ReplayCollector:
    """Replay collector that serves filing metadata and payload from fixture."""

    def __init__(self, payload: dict[str, object]) -> None:
        filing_obj = payload.get("filing")
        if not isinstance(filing_obj, dict):
            raise ValueError("Fixture payload is missing filing metadata.")
        report_period_end = filing_obj.get("report_period_end")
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
        )
        self._payload = payload
        self.fetch_calls = 0
        self.download_calls = 0

    def get_latest_annual_filing(self, ticker: str) -> FilingRef:
        self.fetch_calls += 1
        assert ticker == self._filing.ticker
        return self._filing

    def download_filing_xbrl(self, filing: FilingRef) -> dict[str, object]:
        self.download_calls += 1
        assert filing.accession_number == self._filing.accession_number
        return self._payload


def test_run_aapl_tracer_with_offline_replay_collector(tmp_path: Path) -> None:
    """Tracer should execute full orchestration against replayed live snapshot data."""

    payload = json.loads(
        Path("tests/fixtures/aapl_latest_10k_live_snapshot.json").read_text(encoding="utf-8")
    )
    collector = _ReplayCollector(payload=payload)
    raw_store = RawArtifactStore(raw_data_dir=tmp_path / "raw")

    metrics = run_aapl_tracer(
        ticker=collector._filing.ticker,
        sec_client=collector,
        raw_store=raw_store,
    )

    assert collector.fetch_calls == 1
    assert collector.download_calls == 1

    filing_obj = payload.get("filing")
    assert isinstance(filing_obj, dict)
    report_period_end = filing_obj.get("report_period_end")
    assert isinstance(report_period_end, str)
    expected_period_end = date.fromisoformat(report_period_end)
    metric_pairs = {(metric.metric, metric.period_end) for metric in metrics}
    assert ("revenue", expected_period_end) in metric_pairs
    assert ("net_income", expected_period_end) in metric_pairs

    raw_path = (
        tmp_path / "raw" / collector._filing.cik / collector._filing.accession_number / "facts.json"
    )
    assert raw_path.exists()
