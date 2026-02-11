"""Domain objects for filing references and parsed metric facts."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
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
    accepted_at: datetime | None = None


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
    decimals: int | None = None
    fiscal_year: int | None = None
    fiscal_period: str | None = None


@dataclass(frozen=True, slots=True)
class MetricHistoryRow:
    """One resolved metric row for analytical history queries."""

    company_cik: str
    metric: MetricName
    value: Decimal
    unit: str
    period_start: date | None
    period_end: date
    fiscal_year: int | None
    fiscal_period: str | None
    accession_number: str
    context_id: str
    filing_date: date
    accepted_at: datetime | None


@dataclass(frozen=True, slots=True)
class CompanyMetricOption:
    """Company selector option with available metric data."""

    cik: str
    ticker: str
    name: str


@dataclass(frozen=True, slots=True)
class IngestResult:
    """Summary of one filing ingest transaction."""

    company_cik: str
    accession_number: str
    filing_id: int
    fact_count: int
