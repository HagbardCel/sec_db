"""Domain entities and contracts for SEC scraper workflows."""

from sec_scraper.domain.batch import (
    BATCH_REPORT_SCHEMA_VERSION,
    BatchFailureCode,
    BatchResultStatus,
    BatchRunSummary,
    MetricCoverageStat,
    SkipReason,
    TickerBatchResult,
    get_batch_report_json_schema,
    validate_batch_report,
)
from sec_scraper.domain.constituents import Constituent, ConstituentProvider
from sec_scraper.domain.filings import (
    CompanyMetricOption,
    FilingRef,
    IngestResult,
    MetricFact,
    MetricHistoryRow,
)
from sec_scraper.domain.metrics import (
    CANONICAL_METRIC_ALIASES,
    PREFERRED_METRIC_TAG,
    TARGET_METRICS,
    MetricName,
)

__all__ = [
    "BatchRunSummary",
    "BATCH_REPORT_SCHEMA_VERSION",
    "BatchFailureCode",
    "BatchResultStatus",
    "CANONICAL_METRIC_ALIASES",
    "CompanyMetricOption",
    "Constituent",
    "ConstituentProvider",
    "FilingRef",
    "IngestResult",
    "MetricCoverageStat",
    "MetricFact",
    "MetricHistoryRow",
    "MetricName",
    "PREFERRED_METRIC_TAG",
    "TARGET_METRICS",
    "TickerBatchResult",
    "SkipReason",
    "get_batch_report_json_schema",
    "validate_batch_report",
]
