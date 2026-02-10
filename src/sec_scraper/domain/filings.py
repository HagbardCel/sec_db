"""Domain objects for filing references and parsed metric facts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from sec_scraper.domain.metrics import MetricName


@dataclass(frozen=True, slots=True)
class FilingRef:
    """Reference data for one SEC filing artifact."""

    ticker: str
    cik: str
    accession_number: str
    form_type: str
    filing_date: date
    report_period_end: date | None


@dataclass(frozen=True, slots=True)
class MetricFact:
    """Canonical financial metric parsed from filing facts."""

    metric: MetricName
    value: Decimal
    unit: str
    period_start: date | None
    period_end: date
    context_id: str
    source_tag: str
