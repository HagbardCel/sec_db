"""Phase 3 batch ingestion entrypoint for ticker-universe subset processing."""

from __future__ import annotations

import argparse
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from sec_scraper.collectors import (
    CuratedSubsetProvider,
    FallbackConstituentProvider,
    RawArtifactStore,
    SecClient,
    SecCompanyTickersProvider,
)
from sec_scraper.config import configure_batch_run_file_logging, configure_logging
from sec_scraper.config.settings import Settings, get_settings
from sec_scraper.domain.constituents import ConstituentProvider
from sec_scraper.pipeline.batch_acceptance import evaluate_phase3_acceptance
from sec_scraper.pipeline.batch_ingest import (
    run_batch_ingest,
    summarize_failure_codes,
    summarize_skip_reasons,
)
from sec_scraper.pipeline.batch_report_schema import (
    get_batch_report_json_schema,
    validate_batch_report,
)
from sec_scraper.storage import create_engine_from_settings, create_session_factory

logger = logging.getLogger(__name__)


def main() -> None:
    """Run Phase 3 batch ingest and persist machine-readable run artifacts."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--provider", choices=["curated", "sec", "fallback"], default="fallback")
    parser.add_argument("--limit", type=int, default=None)
    parser.add_argument(
        "--ticker",
        action="append",
        dest="tickers",
        default=None,
        help="Optional ticker filter. Repeat the flag to include multiple tickers.",
    )
    parser.add_argument("--run-id", default=None)
    parser.add_argument("--report-path", type=Path, default=None)
    parser.add_argument("--schema-path", type=Path, default=None)
    parser.add_argument("--log-dir", type=Path, default=None)
    parser.add_argument("--max-failure-rate", type=float, default=None)
    parser.add_argument("--acceptance-check", action="store_true")
    parser.add_argument("--min-acceptance-tickers", type=int, default=50)
    parser.add_argument("--max-acceptance-tickers", type=int, default=100)
    parser.add_argument("--min-revenue-hit-rate", type=float, default=None)
    parser.add_argument("--min-net-income-hit-rate", type=float, default=None)
    parser.add_argument("--skip-policy", choices=["strict"], default="strict")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)
    effective_log_level = settings.batch_log_level.strip() or settings.log_level
    _configure_library_log_levels(effective_log_level)

    if args.limit is not None and args.limit < 1:
        raise SystemExit("--limit must be >= 1.")
    if args.min_acceptance_tickers < 1:
        raise SystemExit("--min-acceptance-tickers must be >= 1.")
    if args.max_acceptance_tickers < args.min_acceptance_tickers:
        raise SystemExit("--max-acceptance-tickers must be >= --min-acceptance-tickers.")
    if args.min_revenue_hit_rate is not None and not 0.0 <= args.min_revenue_hit_rate <= 1.0:
        raise SystemExit("--min-revenue-hit-rate must be between 0.0 and 1.0.")
    if args.min_net_income_hit_rate is not None and not 0.0 <= args.min_net_income_hit_rate <= 1.0:
        raise SystemExit("--min-net-income-hit-rate must be between 0.0 and 1.0.")

    run_id = args.run_id or _generate_run_id()
    max_failure_rate = (
        settings.batch_failure_rate_threshold
        if args.max_failure_rate is None
        else args.max_failure_rate
    )
    if not 0.0 <= max_failure_rate <= 1.0:
        raise SystemExit("--max-failure-rate must be between 0.0 and 1.0.")

    provider = _build_provider(mode=args.provider, settings=settings)
    collector = SecClient(settings=settings)
    raw_store = RawArtifactStore(settings=settings)
    engine = create_engine_from_settings(settings)
    session_factory = create_session_factory(engine)
    log_context = configure_batch_run_file_logging(
        run_id=run_id,
        settings=settings,
        report_dir=args.log_dir,
    )

    try:
        summary = run_batch_ingest(
            constituent_provider=provider,
            collector=collector,
            raw_store=raw_store,
            session_factory=session_factory,
            max_tickers=args.limit or settings.batch_max_tickers,
            tickers=args.tickers,
            fail_fast=settings.batch_fail_fast,
            run_id=run_id,
            provider_mode=args.provider,
            skip_policy=args.skip_policy,
        )

        report_path = _resolve_report_path(settings=settings, explicit_path=args.report_path)
        schema_path = _resolve_schema_path(settings=settings, explicit_path=args.schema_path)
        report_payload = validate_batch_report(summary.to_report_dict())
        schema_payload = get_batch_report_json_schema()

        report_path.parent.mkdir(parents=True, exist_ok=True)
        report_path.write_text(json.dumps(report_payload, indent=2), encoding="utf-8")
        schema_path.parent.mkdir(parents=True, exist_ok=True)
        schema_path.write_text(json.dumps(schema_payload, indent=2), encoding="utf-8")

        failure_code_counts = summarize_failure_codes(summary.results)
        logger.info(
            "batch_completed run_id=%s provider=%s selected=%s attempted=%s skipped=%s "
            "success=%s failures=%s "
            "failure_rate=%.3f report_path=%s schema_path=%s jsonl_log_path=%s summary_log_path=%s",
            run_id,
            args.provider,
            summary.selected_count,
            summary.attempted_count,
            summary.skipped_count,
            summary.success_count,
            summary.failure_count,
            summary.failure_rate,
            report_path,
            schema_path,
            log_context.jsonl_path,
            log_context.summary_path,
            extra={"summary_event": True, "run_id": run_id, "event_type": "batch_completed"},
        )
        logger.info(
            "batch_metric_coverage run_id=%s values=%s",
            run_id,
            {
                metric: {
                    "filings_attempted": stats.filings_attempted,
                    "filings_with_metric": stats.filings_with_metric,
                    "hit_rate": round(stats.hit_rate, 4),
                }
                for metric, stats in summary.metric_coverage.items()
            },
            extra={"summary_event": True, "run_id": run_id, "event_type": "batch_metric_coverage"},
        )
        logger.info(
            "batch_failure_codes run_id=%s values=%s",
            run_id,
            failure_code_counts,
            extra={"summary_event": True, "run_id": run_id, "event_type": "batch_failure_codes"},
        )
        skip_reason_counts = summarize_skip_reasons(summary.results)
        logger.info(
            "batch_skip_reasons run_id=%s values=%s",
            run_id,
            skip_reason_counts,
            extra={"summary_event": True, "run_id": run_id, "event_type": "batch_skip_reasons"},
        )

        acceptance_errors = evaluate_phase3_acceptance(
            summary=summary,
            failure_rate_threshold=max_failure_rate,
            min_tickers=args.min_acceptance_tickers,
            max_tickers=args.max_acceptance_tickers,
            min_revenue_hit_rate=args.min_revenue_hit_rate,
            min_net_income_hit_rate=args.min_net_income_hit_rate,
        )
        if args.acceptance_check:
            if acceptance_errors:
                logger.error(
                    "batch_acceptance_failed run_id=%s issues=%s",
                    run_id,
                    acceptance_errors,
                    extra={
                        "summary_event": True,
                        "run_id": run_id,
                        "event_type": "batch_acceptance_failed",
                    },
                )
                raise SystemExit("Batch acceptance check failed: " + "; ".join(acceptance_errors))
            logger.info(
                "batch_acceptance_passed run_id=%s min_tickers=%s max_tickers=%s threshold=%.3f "
                "min_revenue_hit_rate=%s min_net_income_hit_rate=%s skip_policy=%s",
                run_id,
                args.min_acceptance_tickers,
                args.max_acceptance_tickers,
                max_failure_rate,
                args.min_revenue_hit_rate,
                args.min_net_income_hit_rate,
                args.skip_policy,
                extra={
                    "summary_event": True,
                    "run_id": run_id,
                    "event_type": "batch_acceptance_passed",
                },
            )

        if summary.failure_rate > max_failure_rate:
            raise SystemExit(
                "Batch run exceeded max failure rate threshold: "
                f"failure_rate={summary.failure_rate:.3f}, threshold={max_failure_rate:.3f}"
            )
    finally:
        engine.dispose()
        log_context.close()


def _build_provider(*, mode: str, settings: Settings) -> ConstituentProvider:
    curated = CuratedSubsetProvider(settings=settings)
    sec = SecCompanyTickersProvider(settings=settings)
    if mode == "curated":
        return curated
    if mode == "sec":
        return sec
    return FallbackConstituentProvider(primary=curated, fallback=sec)


def _resolve_report_path(*, settings: Settings, explicit_path: Path | None) -> Path:
    if explicit_path is not None:
        return explicit_path
    timestamp = datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%SZ")
    return settings.batch_report_dir / f"phase3_batch_report_{timestamp}.json"


def _resolve_schema_path(*, settings: Settings, explicit_path: Path | None) -> Path:
    if explicit_path is not None:
        return explicit_path
    return settings.batch_report_dir / "phase3_batch_report.schema.json"


def _generate_run_id() -> str:
    timestamp = datetime.now(tz=UTC).strftime("%Y%m%dT%H%M%SZ")
    return f"{timestamp}_{uuid4().hex[:8]}"


def _configure_library_log_levels(effective_log_level: str) -> None:
    resolved_level = getattr(logging, effective_log_level.upper(), logging.INFO)
    if resolved_level <= logging.DEBUG:
        return
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpxthrottlecache").setLevel(logging.WARNING)


if __name__ == "__main__":
    main()
