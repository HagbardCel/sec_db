"""Backward-compatible wrapper for batch report schema helpers."""

from sec_scraper.domain.batch import (
    BatchRunSummary,
    ValidationError,
    get_batch_report_json_schema,
    validate_batch_report,
)

__all__ = [
    "BatchRunSummary",
    "ValidationError",
    "get_batch_report_json_schema",
    "validate_batch_report",
]
