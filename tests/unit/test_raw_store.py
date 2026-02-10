"""Unit tests for raw filing artifact persistence."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.domain.filings import FilingRef


def test_save_filing_payload_writes_expected_path(tmp_path: Path) -> None:
    """Raw payload should be written to cik/accession/facts.json path."""

    filing = FilingRef(
        ticker="AAPL",
        cik="0000320193",
        accession_number="0000320193-24-000123",
        form_type="10-K",
        filing_date=date(2024, 11, 1),
        report_period_end=date(2024, 9, 28),
    )
    payload = {"facts": [{"concept": "us-gaap:Revenues", "numeric_value": "1"}]}

    store = RawArtifactStore(raw_data_dir=tmp_path / "raw")
    target_path = store.save_filing_payload(filing=filing, payload=payload)

    assert target_path == tmp_path / "raw" / filing.cik / filing.accession_number / "facts.json"
    stored_payload = json.loads(target_path.read_text(encoding="utf-8"))
    assert stored_payload["facts"][0]["concept"] == "us-gaap:Revenues"


def test_save_filing_payload_overwrites_existing_file(tmp_path: Path) -> None:
    """Saving same filing twice should overwrite file with latest payload."""

    filing = FilingRef(
        ticker="AAPL",
        cik="0000320193",
        accession_number="0000320193-24-000123",
        form_type="10-K",
        filing_date=date(2024, 11, 1),
        report_period_end=date(2024, 9, 28),
    )
    store = RawArtifactStore(raw_data_dir=tmp_path / "raw")
    first_payload = {"facts": [{"numeric_value": "1"}]}
    second_payload = {"facts": [{"numeric_value": "2"}]}

    target_path = store.save_filing_payload(filing=filing, payload=first_payload)
    store.save_filing_payload(filing=filing, payload=second_payload)

    stored_payload = json.loads(target_path.read_text(encoding="utf-8"))
    assert stored_payload["facts"][0]["numeric_value"] == "2"
