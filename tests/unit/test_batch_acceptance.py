"""Unit tests for Phase 3 acceptance-check evaluation rules."""

from __future__ import annotations

from datetime import UTC, datetime

from sec_scraper.domain.batch import BatchRunSummary, MetricCoverageStat, TickerBatchResult
from sec_scraper.pipeline.batch_acceptance import evaluate_phase3_acceptance


def test_evaluate_phase3_acceptance_passes_valid_summary() -> None:
    """Acceptance evaluation should return no issues for a valid summary."""

    summary = _build_summary(
        ticker_count=50,
        success_count=48,
        failure_count=2,
        failure_rate=0.04,
        attempted=50,
        matched=49,
    )
    errors = evaluate_phase3_acceptance(
        summary=summary,
        failure_rate_threshold=0.05,
        min_tickers=50,
        max_tickers=100,
    )
    assert errors == []


def test_evaluate_phase3_acceptance_reports_multiple_violations() -> None:
    """Acceptance evaluation should report threshold and coverage violations."""

    summary = _build_summary(
        ticker_count=40,
        success_count=0,
        failure_count=0,
        failure_rate=0.0,
        attempted=0,
        matched=0,
    )
    errors = evaluate_phase3_acceptance(
        summary=summary,
        failure_rate_threshold=0.05,
        min_tickers=50,
        max_tickers=100,
    )

    assert any("attempted_count=0 is below minimum 50" in item for item in errors)
    assert any("all selected tickers were skipped" in item for item in errors)
    assert any("revenue has zero attempted filings" in item for item in errors)
    assert any("net_income has zero attempted filings" in item for item in errors)


def test_evaluate_phase3_acceptance_applies_metric_hit_rate_thresholds() -> None:
    """Acceptance evaluation should fail when metric hit rates are below thresholds."""

    summary = _build_summary(
        ticker_count=50,
        success_count=45,
        failure_count=5,
        failure_rate=0.1,
        attempted=50,
        revenue_matched=30,
        net_income_matched=20,
    )
    errors = evaluate_phase3_acceptance(
        summary=summary,
        failure_rate_threshold=0.2,
        min_tickers=50,
        max_tickers=100,
        min_revenue_hit_rate=0.8,
        min_net_income_hit_rate=0.6,
    )

    assert any("revenue_hit_rate=" in item and "below minimum=0.800" in item for item in errors)
    assert any("net_income_hit_rate=" in item and "below minimum=0.600" in item for item in errors)


def test_evaluate_phase3_acceptance_metric_hit_rate_thresholds_can_pass() -> None:
    """Acceptance evaluation should pass when metric hit rates satisfy thresholds."""

    summary = _build_summary(
        ticker_count=50,
        success_count=48,
        failure_count=2,
        failure_rate=0.04,
        attempted=50,
        revenue_matched=44,
        net_income_matched=40,
    )
    errors = evaluate_phase3_acceptance(
        summary=summary,
        failure_rate_threshold=0.05,
        min_tickers=50,
        max_tickers=100,
        min_revenue_hit_rate=0.85,
        min_net_income_hit_rate=0.8,
    )
    assert errors == []


def _build_summary(
    *,
    ticker_count: int,
    success_count: int,
    failure_count: int,
    failure_rate: float,
    attempted: int,
    matched: int | None = None,
    revenue_matched: int | None = None,
    net_income_matched: int | None = None,
) -> BatchRunSummary:
    if matched is not None:
        revenue_matched = matched
        net_income_matched = matched
    if revenue_matched is None or net_income_matched is None:
        raise ValueError("Provide matched or both revenue_matched and net_income_matched.")

    results: list[TickerBatchResult] = []
    for index in range(ticker_count):
        if index < success_count:
            results.append(
                TickerBatchResult(
                    ticker=f"T{index}",
                    requested_cik=f"{index:010d}",
                    status="success",
                    company_cik=f"{index:010d}",
                    accession_number=f"{index:010d}-24-000001",
                    parsed_metric_count=2,
                    fact_count=2,
                    source_path=f"data/raw/{index:010d}/facts.json",
                    duration_seconds=1.0,
                )
            )
            continue
        if index < attempted:
            results.append(
                TickerBatchResult(
                    ticker=f"F{index}",
                    requested_cik=f"{index:010d}",
                    status="failed",
                    parsed_metric_count=0,
                    fact_count=0,
                    duration_seconds=1.0,
                    error_code="filing_lookup_error",
                    error_message="failure",
                )
            )
            continue
        results.append(
            TickerBatchResult(
                ticker=f"S{index}",
                requested_cik=f"{index:010d}",
                status="skipped",
                parsed_metric_count=0,
                fact_count=0,
                duration_seconds=0.0,
                skip_reason="requested_ticker_not_found",
                skip_detail="requested ticker not found",
            )
        )
    return BatchRunSummary(
        run_id="acceptance",
        provider_mode="curated",
        started_at=datetime(2026, 2, 10, 0, 0, tzinfo=UTC),
        completed_at=datetime(2026, 2, 10, 0, 1, tzinfo=UTC),
        ticker_count=ticker_count,
        selected_count=ticker_count,
        attempted_count=attempted,
        skipped_count=ticker_count - attempted,
        success_count=success_count,
        failure_count=failure_count,
        failure_rate=failure_rate,
        coverage_basis="downloaded_payloads",
        results=results,
        metric_coverage={
            "revenue": MetricCoverageStat(
                metric="revenue",
                filings_attempted=attempted,
                filings_with_metric=revenue_matched,
            ),
            "net_income": MetricCoverageStat(
                metric="net_income",
                filings_attempted=attempted,
                filings_with_metric=net_income_matched,
            ),
        },
    )
