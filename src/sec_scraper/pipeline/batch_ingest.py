"""Batch ingestion orchestration for Phase 3 universe-subset scaling."""

from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from time import perf_counter
from typing import Literal, Protocol

from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from sec_scraper.domain.batch import (
    BatchFailureCode,
    BatchRunSummary,
    MetricCoverageStat,
    SkipReason,
    TickerBatchResult,
)
from sec_scraper.domain.constituents import Constituent, ConstituentProvider
from sec_scraper.domain.filings import FilingRef
from sec_scraper.domain.metrics import TARGET_METRICS, MetricName
from sec_scraper.parsers.metric_parser import (
    parse_canonical_metrics,
    summarize_metric_candidates,
    summarize_metric_presence,
    validate_metrics_against_payload,
)
from sec_scraper.pipeline.ingest import ingest_parsed_facts

logger = logging.getLogger(__name__)

_BatchStage = Literal["lookup", "download", "parse", "validate", "ingest", "unknown"]
_SkipPolicy = Literal["strict"]


class _CollectorLike(Protocol):
    """Subset of collector behavior required by the batch ingest pipeline."""

    def get_latest_annual_filing(self, ticker: str) -> FilingRef:
        """Return latest annual filing metadata for one ticker."""

    def download_filing_xbrl(self, filing: FilingRef) -> dict[str, object]:
        """Download normalized XBRL payload for one filing."""


class _RawStoreLike(Protocol):
    """Minimal raw payload persistence contract for batch ingest."""

    def save_filing_payload(self, filing: FilingRef, payload: dict[str, object]) -> Path:
        """Persist filing payload and return source path."""


@dataclass(slots=True)
class _MetricCoverageAccumulator:
    filings_attempted: int = 0
    filings_with_metric: int = 0


@dataclass(slots=True)
class _SelectionOutcome:
    selected: list[Constituent]
    skipped: list[TickerBatchResult]


def run_batch_ingest(
    *,
    constituent_provider: ConstituentProvider,
    collector: _CollectorLike,
    raw_store: _RawStoreLike,
    session_factory: sessionmaker[Session],
    max_tickers: int,
    tickers: Sequence[str] | None = None,
    fail_fast: bool = False,
    run_id: str = "manual",
    provider_mode: str = "unknown",
    skip_policy: _SkipPolicy = "strict",
) -> BatchRunSummary:
    """Run sequential ticker batch ingest with per-ticker failure isolation."""

    started_at = datetime.now(tz=UTC)
    _log_event(
        logging.INFO,
        "batch_run_started",
        run_id=run_id,
        provider_mode=provider_mode,
        max_tickers=max_tickers,
        tickers_filter=list(tickers) if tickers else None,
        skip_policy=skip_policy,
        summary_event=True,
    )

    try:
        all_constituents = constituent_provider.get_constituents()
    except Exception as exc:
        _log_event(
            logging.ERROR,
            "constituents_load_failed",
            run_id=run_id,
            provider_mode=provider_mode,
            error_code="constituent_source_error",
            error_message=f"{exc.__class__.__name__}: {exc}",
            summary_event=True,
        )
        raise RuntimeError("constituent_source_error") from exc

    selection = _select_constituents(
        constituents=all_constituents,
        max_tickers=max_tickers,
        tickers=tickers,
        skip_policy=skip_policy,
    )
    selected_constituents = selection.selected
    _log_event(
        logging.INFO,
        "constituents_selected",
        run_id=run_id,
        provider_mode=provider_mode,
        available_count=len(all_constituents),
        selected_count=len(selected_constituents) + len(selection.skipped),
        attempted_selected_count=len(selected_constituents),
        skipped_preflight_count=len(selection.skipped),
        summary_event=True,
    )
    if not selected_constituents and not selection.skipped:
        raise ValueError("No constituents selected for batch ingest.")

    coverage = {metric: _MetricCoverageAccumulator() for metric in TARGET_METRICS}
    results: list[TickerBatchResult] = list(selection.skipped)
    parse_duration_ms: list[float] = []
    parse_candidate_totals = {metric: 0 for metric in TARGET_METRICS}
    for skipped_row in selection.skipped:
        _log_event(
            logging.WARNING,
            "ticker_skipped",
            run_id=run_id,
            ticker=skipped_row.ticker,
            requested_cik=skipped_row.requested_cik,
            skip_reason=skipped_row.skip_reason,
            skip_detail=skipped_row.skip_detail,
            summary_event=True,
        )

    attempted_total = len(selected_constituents)
    for ticker_index, constituent in enumerate(selected_constituents, start=1):
        started = perf_counter()
        stage: _BatchStage = "lookup"
        stage_started = perf_counter()
        stage_durations_ms: dict[str, float] = {}
        _log_event(
            logging.INFO,
            "ticker_started",
            run_id=run_id,
            ticker=constituent.ticker,
            requested_cik=constituent.cik,
            ticker_index=ticker_index,
            attempted_total=attempted_total,
            summary_event=True,
        )
        try:
            filing = collector.get_latest_annual_filing(constituent.ticker)
            stage_durations_ms["lookup_ms"] = _elapsed_ms(stage_started)
            _log_event(
                logging.INFO,
                "ticker_lookup_completed",
                run_id=run_id,
                ticker=constituent.ticker,
                requested_cik=constituent.cik,
                accession_number=filing.accession_number,
                filing_date=filing.filing_date.isoformat(),
                form_type=filing.form_type,
                stage_duration_ms=stage_durations_ms["lookup_ms"],
            )

            stage = "download"
            stage_started = perf_counter()
            payload = collector.download_filing_xbrl(filing=filing)
            source_path = raw_store.save_filing_payload(filing=filing, payload=payload)
            raw_fact_count = _safe_fact_count(payload)
            stage_durations_ms["download_ms"] = _elapsed_ms(stage_started)
            for metric in TARGET_METRICS:
                coverage[metric].filings_attempted += 1
            _log_event(
                logging.INFO,
                "ticker_download_completed",
                run_id=run_id,
                ticker=constituent.ticker,
                requested_cik=constituent.cik,
                accession_number=filing.accession_number,
                source_path=str(source_path),
                raw_fact_count=raw_fact_count,
                stage_duration_ms=stage_durations_ms["download_ms"],
            )

            stage = "parse"
            stage_started = perf_counter()
            candidate_counts = summarize_metric_candidates(payload=payload)
            metrics = parse_canonical_metrics(payload=payload)
            presence = summarize_metric_presence(metrics)
            stage_durations_ms["parse_ms"] = _elapsed_ms(stage_started)
            parse_duration_ms.append(stage_durations_ms["parse_ms"])
            for metric in TARGET_METRICS:
                if presence[metric]:
                    coverage[metric].filings_with_metric += 1
                parse_candidate_totals[metric] += candidate_counts[metric]

            selected_rows = [
                {
                    "metric": item.metric,
                    "source_tag": item.source_tag,
                    "period_end": item.period_end.isoformat(),
                    "context_id": item.context_id,
                    "decimals": item.decimals,
                }
                for item in metrics[:20]
            ]
            _log_event(
                logging.INFO,
                "ticker_parse_completed",
                run_id=run_id,
                ticker=constituent.ticker,
                requested_cik=constituent.cik,
                accession_number=filing.accession_number,
                raw_fact_count=raw_fact_count,
                metric_candidate_counts=candidate_counts,
                metric_presence=presence,
                parsed_metric_count=len(metrics),
                selected_rows=selected_rows,
                selected_rows_truncated=(len(metrics) > 20),
                stage_duration_ms=stage_durations_ms["parse_ms"],
            )

            stage = "validate"
            stage_started = perf_counter()
            validate_metrics_against_payload(metrics=metrics, payload=payload)
            stage_durations_ms["validate_ms"] = _elapsed_ms(stage_started)
            _log_event(
                logging.INFO,
                "ticker_validate_completed",
                run_id=run_id,
                ticker=constituent.ticker,
                requested_cik=constituent.cik,
                accession_number=filing.accession_number,
                validated_metric_count=len(metrics),
                stage_duration_ms=stage_durations_ms["validate_ms"],
            )

            stage = "ingest"
            stage_started = perf_counter()
            ingest_result = ingest_parsed_facts(
                payload=payload,
                metrics=metrics,
                source_path=source_path,
                session_factory=session_factory,
            )
            stage_durations_ms["ingest_ms"] = _elapsed_ms(stage_started)
            duration = perf_counter() - started
            results.append(
                TickerBatchResult(
                    ticker=constituent.ticker,
                    requested_cik=constituent.cik,
                    status="success",
                    company_cik=ingest_result.company_cik,
                    accession_number=ingest_result.accession_number,
                    parsed_metric_count=len(metrics),
                    fact_count=ingest_result.fact_count,
                    source_path=str(source_path),
                    duration_seconds=duration,
                )
            )
            _log_event(
                logging.INFO,
                "ticker_ingest_completed",
                run_id=run_id,
                ticker=constituent.ticker,
                requested_cik=constituent.cik,
                company_cik=ingest_result.company_cik,
                accession_number=ingest_result.accession_number,
                parsed_metric_count=len(metrics),
                fact_count=ingest_result.fact_count,
                duration_ms=round(duration * 1000, 3),
                lookup_ms=stage_durations_ms.get("lookup_ms"),
                download_ms=stage_durations_ms.get("download_ms"),
                parse_ms=stage_durations_ms.get("parse_ms"),
                validate_ms=stage_durations_ms.get("validate_ms"),
                ingest_ms=stage_durations_ms.get("ingest_ms"),
                summary_event=True,
            )
        except Exception as exc:
            stage_durations_ms.setdefault(f"{stage}_ms", _elapsed_ms(stage_started))
            duration = perf_counter() - started
            error_code = _classify_failure(stage=stage, exc=exc)
            error_message = f"{exc.__class__.__name__}: {exc}"
            results.append(
                TickerBatchResult(
                    ticker=constituent.ticker,
                    requested_cik=constituent.cik,
                    status="failed",
                    parsed_metric_count=0,
                    fact_count=0,
                    duration_seconds=duration,
                    error_code=error_code,
                    error_message=error_message,
                )
            )
            _log_event(
                logging.ERROR,
                "ticker_failed",
                run_id=run_id,
                ticker=constituent.ticker,
                requested_cik=constituent.cik,
                stage=stage,
                error_code=error_code,
                error_message=error_message,
                duration_ms=round(duration * 1000, 3),
                lookup_ms=stage_durations_ms.get("lookup_ms"),
                download_ms=stage_durations_ms.get("download_ms"),
                parse_ms=stage_durations_ms.get("parse_ms"),
                validate_ms=stage_durations_ms.get("validate_ms"),
                ingest_ms=stage_durations_ms.get("ingest_ms"),
                summary_event=True,
                exc_info=True,
            )
            if fail_fast:
                _log_event(
                    logging.WARNING,
                    "batch_fail_fast_stop",
                    run_id=run_id,
                    ticker=constituent.ticker,
                    summary_event=True,
                )
                break

    _log_parse_aggregate(
        run_id=run_id,
        parse_duration_ms=parse_duration_ms,
        parse_candidate_totals=parse_candidate_totals,
    )

    completed_at = datetime.now(tz=UTC)
    success_count = sum(1 for row in results if row.status == "success")
    failure_count = sum(1 for row in results if row.status == "failed")
    skipped_count = sum(1 for row in results if row.status == "skipped")
    attempted_count = success_count + failure_count
    failure_rate = failure_count / attempted_count if attempted_count else 0.0

    skip_reason_counts = summarize_skip_reasons(results)
    if skip_reason_counts:
        skipped_rows = [row for row in results if row.status == "skipped"]
        skipped_preview = [
            {"ticker": row.ticker, "skip_reason": row.skip_reason, "skip_detail": row.skip_detail}
            for row in skipped_rows[:20]
        ]
        _log_event(
            logging.WARNING,
            "batch_skipped_summary",
            run_id=run_id,
            skipped_count=skipped_count,
            skip_reason_counts=skip_reason_counts,
            skipped_rows_preview=skipped_preview,
            skipped_rows_truncated=(len(skipped_rows) > 20),
            summary_event=True,
        )

    summary = BatchRunSummary(
        run_id=run_id,
        provider_mode=provider_mode,
        started_at=started_at,
        completed_at=completed_at,
        ticker_count=len(results),
        selected_count=len(results),
        attempted_count=attempted_count,
        skipped_count=skipped_count,
        success_count=success_count,
        failure_count=failure_count,
        failure_rate=failure_rate,
        coverage_basis="downloaded_payloads",
        results=results,
        metric_coverage={
            metric: MetricCoverageStat(
                metric=metric,
                filings_attempted=coverage[metric].filings_attempted,
                filings_with_metric=coverage[metric].filings_with_metric,
            )
            for metric in TARGET_METRICS
        },
    )
    _log_event(
        logging.INFO,
        "batch_run_completed",
        run_id=run_id,
        provider_mode=provider_mode,
        ticker_count=summary.ticker_count,
        attempted_count=summary.attempted_count,
        skipped_count=summary.skipped_count,
        success_count=summary.success_count,
        failure_count=summary.failure_count,
        failure_rate=summary.failure_rate,
        metric_coverage={
            metric: stats.hit_rate for metric, stats in summary.metric_coverage.items()
        },
        summary_event=True,
    )
    return summary


def _log_event(
    level: int,
    event_type: str,
    *,
    summary_event: bool = False,
    exc_info: bool = False,
    **fields: object,
) -> None:
    logger.log(
        level,
        event_type,
        extra={
            "event_type": event_type,
            "summary_event": summary_event,
            **fields,
        },
        exc_info=exc_info,
    )


def _classify_failure(*, stage: _BatchStage, exc: Exception) -> BatchFailureCode:
    if stage == "lookup":
        return "filing_lookup_error"
    if stage == "download":
        return "download_error"
    if stage == "parse":
        return "parse_error"
    if stage == "validate":
        return "validation_error"
    if stage == "ingest" or isinstance(exc, SQLAlchemyError):
        return "ingest_error"
    return "unexpected_error"


def _safe_fact_count(payload: dict[str, object]) -> int:
    facts_obj = payload.get("facts")
    if not isinstance(facts_obj, list):
        return 0
    return len(facts_obj)


def _elapsed_ms(started: float) -> float:
    return round((perf_counter() - started) * 1000, 3)


def _log_parse_aggregate(
    *,
    run_id: str,
    parse_duration_ms: list[float],
    parse_candidate_totals: Mapping[MetricName, int],
) -> None:
    if not parse_duration_ms:
        _log_event(
            logging.INFO,
            "batch_parse_aggregate",
            run_id=run_id,
            parse_runs=0,
            parse_candidate_totals=parse_candidate_totals,
            summary_event=True,
        )
        return

    sorted_durations = sorted(parse_duration_ms)
    _log_event(
        logging.INFO,
        "batch_parse_aggregate",
        run_id=run_id,
        parse_runs=len(parse_duration_ms),
        avg_parse_ms=round(sum(parse_duration_ms) / len(parse_duration_ms), 3),
        p50_parse_ms=_percentile(sorted_durations, 0.50),
        p95_parse_ms=_percentile(sorted_durations, 0.95),
        max_parse_ms=round(sorted_durations[-1], 3),
        parse_candidate_totals=dict(parse_candidate_totals),
        summary_event=True,
    )


def _percentile(sorted_values: Sequence[float], quantile: float) -> float:
    if not sorted_values:
        return 0.0
    if len(sorted_values) == 1:
        return round(sorted_values[0], 3)

    rank = (len(sorted_values) - 1) * quantile
    lower_idx = int(rank)
    upper_idx = min(lower_idx + 1, len(sorted_values) - 1)
    lower = sorted_values[lower_idx]
    upper = sorted_values[upper_idx]
    weight = rank - lower_idx
    return round(lower + (upper - lower) * weight, 3)


def _select_constituents(
    *,
    constituents: Sequence[Constituent],
    max_tickers: int,
    tickers: Sequence[str] | None,
    skip_policy: _SkipPolicy,
) -> _SelectionOutcome:
    if skip_policy != "strict":
        raise ValueError(f"Unsupported skip_policy: {skip_policy}")

    allowed = _normalize_requested_tickers(tickers)
    allowed_set = set(allowed) if allowed is not None else None

    selected: list[Constituent] = []
    skipped: list[TickerBatchResult] = []
    seen: set[str] = set()
    for row in constituents:
        ticker = row.ticker.strip().upper()
        if allowed_set is not None and ticker not in allowed_set:
            continue
        if ticker in seen:
            skipped.append(
                _build_skipped_result(
                    ticker=ticker or "<unknown>",
                    requested_cik=row.cik.strip() or "<unknown>",
                    skip_reason="duplicate_ticker",
                    skip_detail="Ticker repeated in provider universe; duplicate row skipped.",
                )
            )
            continue
        if not _is_valid_ticker(ticker):
            skipped.append(
                _build_skipped_result(
                    ticker=ticker or "<unknown>",
                    requested_cik=row.cik.strip() or "<unknown>",
                    skip_reason="invalid_ticker_format",
                    skip_detail="Ticker is empty or contains invalid whitespace/characters.",
                )
            )
            continue
        normalized_cik = row.cik.strip()
        if not _is_valid_cik(normalized_cik):
            skipped.append(
                _build_skipped_result(
                    ticker=ticker,
                    requested_cik=normalized_cik or "<unknown>",
                    skip_reason="invalid_cik_format",
                    skip_detail="CIK must be numeric for SEC lookup.",
                )
            )
            continue
        selected.append(
            Constituent(
                ticker=ticker,
                cik=normalized_cik.zfill(10),
                name=row.name,
                source=row.source,
                as_of=row.as_of,
            )
        )
        seen.add(ticker)
        if len(selected) >= max_tickers:
            break

    if allowed is not None:
        available_tickers = {
            row.ticker.strip().upper()
            for row in constituents
            if _is_valid_ticker(row.ticker.strip().upper())
        }
        missing_tickers = [ticker for ticker in allowed if ticker not in available_tickers]
        for ticker in missing_tickers:
            skipped.append(
                _build_skipped_result(
                    ticker=ticker,
                    requested_cik="<unknown>",
                    skip_reason="requested_ticker_not_found",
                    skip_detail="Ticker requested via --ticker was not found in provider universe.",
                )
            )

    return _SelectionOutcome(selected=selected, skipped=skipped)


def _normalize_requested_tickers(tickers: Sequence[str] | None) -> list[str] | None:
    if not tickers:
        return None
    ordered: list[str] = []
    seen: set[str] = set()
    for item in tickers:
        normalized = item.strip().upper()
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        ordered.append(normalized)
    return ordered


def _is_valid_ticker(value: str) -> bool:
    if not value:
        return False
    if any(char.isspace() for char in value):
        return False
    if len(value) > 15:
        return False
    return any(char.isalnum() for char in value)


def _is_valid_cik(value: str) -> bool:
    return bool(value) and value.isdigit()


def _build_skipped_result(
    *,
    ticker: str,
    requested_cik: str,
    skip_reason: SkipReason,
    skip_detail: str,
) -> TickerBatchResult:
    return TickerBatchResult(
        ticker=ticker,
        requested_cik=requested_cik,
        status="skipped",
        parsed_metric_count=0,
        fact_count=0,
        duration_seconds=0.0,
        skip_reason=skip_reason,
        skip_detail=skip_detail,
    )


def summarize_failure_codes(results: Sequence[TickerBatchResult]) -> dict[BatchFailureCode, int]:
    """Return counts of per-ticker failure codes from a batch summary result set."""

    counts: dict[BatchFailureCode, int] = {}
    for row in results:
        if row.error_code is None:
            continue
        counts[row.error_code] = counts.get(row.error_code, 0) + 1
    return counts


def summarize_skip_reasons(results: Sequence[TickerBatchResult]) -> dict[SkipReason, int]:
    """Return counts of preflight skip reasons from a batch summary result set."""

    counts: dict[SkipReason, int] = {}
    for row in results:
        if row.skip_reason is None:
            continue
        counts[row.skip_reason] = counts.get(row.skip_reason, 0) + 1
    return counts
