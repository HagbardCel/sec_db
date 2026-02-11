"""Acceptance-check helpers for Phase 3 batch runs."""

from __future__ import annotations

from sec_scraper.domain.batch import BatchRunSummary
from sec_scraper.domain.metrics import TARGET_METRICS


def evaluate_phase3_acceptance(
    *,
    summary: BatchRunSummary,
    failure_rate_threshold: float,
    min_tickers: int,
    max_tickers: int,
    min_revenue_hit_rate: float | None = None,
    min_net_income_hit_rate: float | None = None,
) -> list[str]:
    """Return Phase 3 acceptance violations for a batch run summary."""

    errors: list[str] = []
    if summary.attempted_count < min_tickers:
        errors.append(
            f"processed attempted_count={summary.attempted_count} is below minimum {min_tickers}"
        )
    if summary.attempted_count > max_tickers:
        errors.append(
            f"processed attempted_count={summary.attempted_count} exceeds maximum {max_tickers}"
        )
    if summary.attempted_count == 0 and summary.skipped_count > 0:
        errors.append("no tickers attempted; all selected tickers were skipped")
    if summary.failure_rate > failure_rate_threshold:
        errors.append(
            "failure_rate="
            f"{summary.failure_rate:.3f} exceeds threshold={failure_rate_threshold:.3f}"
        )

    for metric in TARGET_METRICS:
        stats = summary.metric_coverage.get(metric)
        if stats is None:
            errors.append(f"missing metric coverage for {metric}")
            continue
        if stats.filings_attempted == 0:
            errors.append(f"metric coverage for {metric} has zero attempted filings")

    revenue_stats = summary.metric_coverage.get("revenue")
    if (
        min_revenue_hit_rate is not None
        and revenue_stats is not None
        and revenue_stats.hit_rate < min_revenue_hit_rate
    ):
        errors.append(
            "revenue_hit_rate="
            f"{revenue_stats.hit_rate:.3f} is below minimum={min_revenue_hit_rate:.3f}"
        )

    net_income_stats = summary.metric_coverage.get("net_income")
    if (
        min_net_income_hit_rate is not None
        and net_income_stats is not None
        and net_income_stats.hit_rate < min_net_income_hit_rate
    ):
        errors.append(
            "net_income_hit_rate="
            f"{net_income_stats.hit_rate:.3f} is below minimum={min_net_income_hit_rate:.3f}"
        )
    return errors
