"""Unit tests for Phase 3 batch report schema contract."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path

import pytest
from pydantic import ValidationError

from sec_scraper.domain.batch import BatchRunSummary, MetricCoverageStat, TickerBatchResult
from sec_scraper.pipeline.batch_report_schema import (
    get_batch_report_json_schema,
    validate_batch_report,
)


def test_validate_batch_report_accepts_valid_payload() -> None:
    """Schema validator should accept report payload emitted by BatchRunSummary."""

    payload = _build_summary().to_report_dict()
    validated = validate_batch_report(payload)

    assert validated["schema_version"] == "1.1"
    assert validated["ticker_count"] == 2
    assert validated["attempted_count"] == 2
    assert validated["skipped_count"] == 0


def test_validate_batch_report_rejects_failure_rate_mismatch() -> None:
    """Schema validator should reject inconsistent aggregate counters."""

    payload = _build_summary().to_report_dict()
    payload["failure_rate"] = 0.9

    with pytest.raises(ValidationError):
        validate_batch_report(payload)


def test_schema_file_matches_generated_schema() -> None:
    """Committed schema file should match generated schema contract."""

    committed_path = Path("resources/schemas/phase3_batch_report.schema.json")
    committed = json.loads(committed_path.read_text(encoding="utf-8"))
    generated = get_batch_report_json_schema()

    assert committed == generated


def test_validate_batch_report_accepts_legacy_v10_payload() -> None:
    """Validator should normalize v1.0 payloads to the active schema."""

    payload = _build_summary().to_report_dict()
    payload["schema_version"] = "1.0"
    payload.pop("selected_count", None)
    payload.pop("attempted_count", None)
    payload.pop("skipped_count", None)

    validated = validate_batch_report(payload)

    assert validated["schema_version"] == "1.1"
    assert validated["selected_count"] == validated["ticker_count"]
    assert validated["attempted_count"] == validated["success_count"] + validated["failure_count"]
    assert validated["skipped_count"] == 0


def _build_summary() -> BatchRunSummary:
    return BatchRunSummary(
        started_at=datetime(2026, 2, 10, 0, 0, tzinfo=UTC),
        completed_at=datetime(2026, 2, 10, 0, 1, tzinfo=UTC),
        ticker_count=2,
        selected_count=2,
        attempted_count=2,
        skipped_count=0,
        success_count=1,
        failure_count=1,
        failure_rate=0.5,
        coverage_basis="downloaded_payloads",
        results=[
            TickerBatchResult(
                ticker="AAPL",
                requested_cik="0000320193",
                status="success",
                company_cik="0000320193",
                accession_number="0000320193-24-000123",
                parsed_metric_count=2,
                fact_count=2,
                source_path="data/raw/0000320193/0000320193-24-000123/facts.json",
                duration_seconds=1.2,
            ),
            TickerBatchResult(
                ticker="FAIL",
                requested_cik="0000000000",
                status="failed",
                company_cik=None,
                accession_number=None,
                parsed_metric_count=0,
                fact_count=0,
                source_path=None,
                duration_seconds=0.7,
                error_code="unexpected_error",
                error_message="RuntimeError: failed",
            ),
        ],
        metric_coverage={
            "revenue": MetricCoverageStat(
                metric="revenue",
                filings_attempted=1,
                filings_with_metric=1,
            ),
            "net_income": MetricCoverageStat(
                metric="net_income",
                filings_attempted=1,
                filings_with_metric=1,
            ),
        },
    )
