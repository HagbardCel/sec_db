"""Phase 1 tracer workflow: fetch, parse, validate for one ticker."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Protocol

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.collectors.sec_client import SecClient
from sec_scraper.config.settings import get_settings
from sec_scraper.domain.filings import FilingRef, MetricFact
from sec_scraper.parsers.metric_parser import (
    parse_canonical_metrics,
    validate_metrics_against_payload,
)

logger = logging.getLogger(__name__)


class FilingCollector(Protocol):
    """Interface for filing retrieval and raw facts download."""

    def get_latest_annual_filing(self, ticker: str) -> FilingRef:
        """Return latest annual filing metadata for a ticker."""

    def download_filing_xbrl(self, filing: FilingRef) -> dict[str, object]:
        """Return raw XBRL facts payload for a filing."""


class ArtifactStore(Protocol):
    """Interface for raw payload persistence."""

    def save_filing_payload(self, filing: FilingRef, payload: dict[str, object]) -> Path:
        """Persist payload and return output path."""


def run_aapl_tracer(
    ticker: str = "AAPL",
    sec_client: FilingCollector | None = None,
    raw_store: ArtifactStore | None = None,
) -> list[MetricFact]:
    """Execute Phase 1 tracer bullet for a single ticker."""

    settings = get_settings()
    collector = sec_client or SecClient(settings=settings)
    store = raw_store or RawArtifactStore(settings=settings)

    filing = collector.get_latest_annual_filing(ticker=ticker)
    logger.info(
        "Selected filing ticker=%s cik=%s accession=%s filing_date=%s form=%s",
        filing.ticker,
        filing.cik,
        filing.accession_number,
        filing.filing_date.isoformat(),
        filing.form_type,
    )

    payload = collector.download_filing_xbrl(filing=filing)
    saved_path = store.save_filing_payload(filing=filing, payload=payload)
    logger.info("Saved raw filing payload path=%s", saved_path)

    metrics = parse_canonical_metrics(payload=payload)
    validate_metrics_against_payload(metrics=metrics, payload=payload)
    logger.info(
        "Parsed metrics count=%s entries=%s",
        len(metrics),
        [
            {
                "metric": item.metric,
                "period_end": item.period_end.isoformat(),
                "value": str(item.value),
            }
            for item in metrics
        ],
    )
    return metrics
