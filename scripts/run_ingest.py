"""Phase 2 ingestion entrypoint for fixture and live SEC workflows."""

from __future__ import annotations

import argparse
import json
import logging
from pathlib import Path

from sqlalchemy.exc import SQLAlchemyError

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.collectors.sec_client import SecClient
from sec_scraper.config.logging import configure_logging
from sec_scraper.config.settings import get_settings
from sec_scraper.parsers.metric_parser import (
    parse_canonical_metrics,
    validate_metrics_against_payload,
)
from sec_scraper.pipeline.ingest import ingest_parsed_facts
from sec_scraper.storage import create_engine_from_settings, create_session_factory
from sec_scraper.storage.repositories import MetricQueryRepository

logger = logging.getLogger(__name__)


def main() -> None:
    """Run fixture or live ingestion and print a concise query summary."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["fixture", "live"], default="fixture")
    parser.add_argument(
        "--fixture-path",
        type=Path,
        default=Path("tests/fixtures/aapl_latest_10k_live_snapshot.json"),
    )
    parser.add_argument("--ticker", default="AAPL")
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    engine = create_engine_from_settings(settings)
    session_factory = create_session_factory(engine)

    try:
        if args.mode == "fixture":
            payload, source_path = _load_fixture_payload(args.fixture_path)
        else:
            payload, source_path = _capture_live_payload(ticker=args.ticker)

        metrics = parse_canonical_metrics(payload=payload)
        validate_metrics_against_payload(metrics=metrics, payload=payload)
        try:
            result = ingest_parsed_facts(
                payload=payload,
                metrics=metrics,
                source_path=source_path,
                session_factory=session_factory,
            )
            with session_factory() as session:
                rows = MetricQueryRepository(session).get_latest_metrics_for_periods(
                    company_cik=result.company_cik
                )
        except SQLAlchemyError as exc:
            raise SystemExit(
                "Ingestion failed due to database error. Ensure migrations are applied "
                "(`make db-upgrade`) and database settings are correct."
            ) from exc

        logger.info(
            "ingestion_completed mode=%s company_cik=%s accession=%s fact_count=%s latest_rows=%s",
            args.mode,
            result.company_cik,
            result.accession_number,
            result.fact_count,
            [
                {
                    "metric": row.metric,
                    "period_end": row.period_end.isoformat(),
                    "value": str(row.value),
                    "accession_number": row.accession_number,
                }
                for row in rows
            ],
        )
    finally:
        engine.dispose()


def _load_fixture_payload(fixture_path: Path) -> tuple[dict[str, object], Path]:
    if not fixture_path.exists():
        raise FileNotFoundError(f"Fixture path does not exist: {fixture_path}")

    payload = json.loads(fixture_path.read_text(encoding="utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("Fixture payload must decode to a JSON object.")
    return payload, fixture_path


def _capture_live_payload(ticker: str) -> tuple[dict[str, object], Path]:
    settings = get_settings()
    client = SecClient(settings=settings)
    raw_store = RawArtifactStore(settings=settings)

    filing = client.get_latest_annual_filing(ticker=ticker)
    payload = client.download_filing_xbrl(filing=filing)
    source_path = raw_store.save_filing_payload(filing=filing, payload=payload)
    return payload, source_path


if __name__ == "__main__":
    main()
