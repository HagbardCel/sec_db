"""Regression test using committed live snapshot fixture for offline validation."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path

from sec_scraper.parsers.metric_parser import (
    parse_canonical_metrics,
    validate_metrics_against_payload,
)


def test_offline_live_snapshot_produces_revenue_and_net_income() -> None:
    """Committed live snapshot should parse and validate both canonical metrics."""

    fixture_path = Path("tests/fixtures/aapl_latest_10k_live_snapshot.json")
    payload = json.loads(fixture_path.read_text(encoding="utf-8"))

    parsed = parse_canonical_metrics(payload=payload)
    validate_metrics_against_payload(metrics=parsed, payload=payload)

    filing = payload.get("filing")
    assert isinstance(filing, dict)
    report_period_end = filing.get("report_period_end")
    assert isinstance(report_period_end, str)
    report_end_date = date.fromisoformat(report_period_end)

    pairs = {(fact.metric, fact.period_end) for fact in parsed}
    assert ("revenue", report_end_date) in pairs
    assert ("net_income", report_end_date) in pairs


def test_offline_live_snapshot_manifest_matches_fixture() -> None:
    """Manifest should match fixture checksum and key filing metadata."""

    fixture_path = Path("tests/fixtures/aapl_latest_10k_live_snapshot.json")
    manifest_path = Path("tests/fixtures/aapl_latest_10k_live_snapshot.manifest.json")

    payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

    fixture_sha256 = hashlib.sha256(fixture_path.read_bytes()).hexdigest()
    assert manifest["sha256"] == fixture_sha256

    filing_obj = payload.get("filing")
    assert isinstance(filing_obj, dict)
    assert manifest["accession_number"] == filing_obj["accession_number"]
    assert manifest["report_period_end"] == filing_obj["report_period_end"]

    facts_obj = payload.get("facts")
    assert isinstance(facts_obj, list)
    assert manifest["facts_count"] == len(facts_obj)

    required_metrics = manifest.get("required_metrics")
    assert isinstance(required_metrics, list)
    parsed = parse_canonical_metrics(payload=payload)
    parsed_metrics = {fact.metric for fact in parsed}
    for required in required_metrics:
        assert required in parsed_metrics
