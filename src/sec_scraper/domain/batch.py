"""Domain models for Phase 3 batch ingestion and report contracts."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from typing import Literal, cast

from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from sec_scraper.domain.metrics import TARGET_METRICS, MetricName

BATCH_REPORT_SCHEMA_VERSION = "1.1"
BatchResultStatus = Literal["success", "failed", "skipped"]
BatchFailureCode = Literal[
    "constituent_source_error",
    "filing_lookup_error",
    "download_error",
    "parse_error",
    "validation_error",
    "ingest_error",
    "unexpected_error",
]
SkipReason = Literal[
    "duplicate_ticker",
    "invalid_ticker_format",
    "invalid_cik_format",
    "requested_ticker_not_found",
]


class MetricCoverageStat(BaseModel):
    """Coverage summary for one canonical metric across processed filings."""

    model_config = ConfigDict(extra="forbid")

    metric: MetricName
    filings_attempted: int = Field(ge=0)
    filings_with_metric: int = Field(ge=0)

    @model_validator(mode="after")
    def _validate_counts(self) -> MetricCoverageStat:
        if self.filings_with_metric > self.filings_attempted:
            raise ValueError("filings_with_metric cannot exceed filings_attempted.")
        return self

    @property
    def hit_rate(self) -> float:
        """Return metric hit-rate in the [0.0, 1.0] range."""

        if self.filings_attempted == 0:
            return 0.0
        return self.filings_with_metric / self.filings_attempted


class TickerBatchResult(BaseModel):
    """Outcome summary for one ticker attempted in a batch run."""

    model_config = ConfigDict(extra="forbid")

    ticker: str
    requested_cik: str
    status: BatchResultStatus
    company_cik: str | None = None
    accession_number: str | None = None
    parsed_metric_count: int = Field(ge=0)
    fact_count: int = Field(ge=0)
    source_path: str | None = None
    duration_seconds: float = Field(ge=0.0)
    error_code: BatchFailureCode | None = None
    error_message: str | None = None
    skip_reason: SkipReason | None = None
    skip_detail: str | None = None

    @model_validator(mode="after")
    def _validate_status_fields(self) -> TickerBatchResult:
        if self.status == "success":
            if self.error_code is not None or self.error_message is not None:
                raise ValueError("success row cannot include error fields.")
            if self.skip_reason is not None or self.skip_detail is not None:
                raise ValueError("success row cannot include skip fields.")
            return self

        if self.status == "failed":
            if self.error_code is None:
                raise ValueError("failed row must include error_code.")
            if self.skip_reason is not None or self.skip_detail is not None:
                raise ValueError("failed row cannot include skip fields.")
            return self

        if self.error_code is not None or self.error_message is not None:
            raise ValueError("skipped row cannot include error fields.")
        if self.skip_reason is None:
            raise ValueError("skipped row must include skip_reason.")
        if self.company_cik is not None or self.accession_number is not None:
            raise ValueError("skipped row cannot include filing identity fields.")
        if self.source_path is not None:
            raise ValueError("skipped row cannot include source_path.")
        return self


class BatchRunSummary(BaseModel):
    """Aggregate outcome for one full batch ingestion run."""

    model_config = ConfigDict(extra="forbid")

    schema_version: Literal["1.1"] = "1.1"
    run_id: str = "manual"
    provider_mode: str = "unknown"
    started_at: datetime
    completed_at: datetime
    ticker_count: int = Field(ge=0)
    selected_count: int = Field(ge=0)
    attempted_count: int = Field(ge=0)
    skipped_count: int = Field(ge=0)
    success_count: int = Field(ge=0)
    failure_count: int = Field(ge=0)
    failure_rate: float = Field(ge=0.0, le=1.0)
    coverage_basis: str = "parsed_payloads"
    results: list[TickerBatchResult]
    metric_coverage: dict[MetricName, MetricCoverageStat]

    @model_validator(mode="before")
    @classmethod
    def _normalize_legacy_payload(cls, payload: object) -> object:
        if not isinstance(payload, Mapping):
            return payload

        normalized = dict(payload)
        schema_version = normalized.get("schema_version")
        if schema_version in (None, "1.0"):
            normalized["schema_version"] = BATCH_REPORT_SCHEMA_VERSION

        ticker_count = normalized.get("ticker_count")
        selected_count = normalized.get("selected_count")
        if selected_count is None and isinstance(ticker_count, int):
            normalized["selected_count"] = ticker_count

        attempted_count = normalized.get("attempted_count")
        if attempted_count is None:
            success_count = normalized.get("success_count")
            failure_count = normalized.get("failure_count")
            if isinstance(success_count, int) and isinstance(failure_count, int):
                normalized["attempted_count"] = success_count + failure_count
            elif isinstance(ticker_count, int):
                normalized["attempted_count"] = ticker_count

        skipped_count = normalized.get("skipped_count")
        if skipped_count is None:
            normalized_selected = normalized.get("selected_count")
            normalized_attempted = normalized.get("attempted_count")
            if isinstance(normalized_selected, int) and isinstance(normalized_attempted, int):
                normalized["skipped_count"] = max(0, normalized_selected - normalized_attempted)
            else:
                normalized["skipped_count"] = 0

        return normalized

    @model_validator(mode="after")
    def _validate_consistency(self) -> BatchRunSummary:
        if self.started_at > self.completed_at:
            raise ValueError("started_at must be <= completed_at.")
        if self.ticker_count != len(self.results):
            raise ValueError("ticker_count must match results length.")
        if self.selected_count != self.ticker_count:
            raise ValueError("selected_count must match ticker_count.")
        if self.success_count + self.failure_count != self.attempted_count:
            raise ValueError("success_count + failure_count must equal attempted_count.")
        if self.attempted_count + self.skipped_count != self.ticker_count:
            raise ValueError("attempted_count + skipped_count must equal ticker_count.")
        expected_failure_rate = (
            self.failure_count / self.attempted_count if self.attempted_count else 0.0
        )
        if abs(expected_failure_rate - self.failure_rate) > 1e-9:
            raise ValueError("failure_rate does not match failure_count/attempted_count.")
        if set(self.metric_coverage.keys()) != set(TARGET_METRICS):
            raise ValueError("metric_coverage must include all canonical target metrics.")
        return self

    def to_report_dict(self) -> dict[str, object]:
        """Return a JSON-compatible report payload."""

        payload = cast(dict[str, object], self.model_dump(mode="json"))
        coverage = cast(dict[str, dict[str, object]], payload["metric_coverage"])
        for metric, stats in self.metric_coverage.items():
            coverage[metric]["hit_rate"] = stats.hit_rate
        return payload

    @classmethod
    def from_report_dict(cls, payload: dict[str, object]) -> BatchRunSummary:
        """Parse and validate a serialized report payload."""

        normalized = dict(payload)
        coverage_obj = normalized.get("metric_coverage")
        if isinstance(coverage_obj, dict):
            normalized_coverage: dict[str, object] = {}
            for metric, stats in coverage_obj.items():
                if isinstance(stats, dict):
                    cleaned = dict(stats)
                    cleaned.pop("hit_rate", None)
                    normalized_coverage[str(metric)] = cleaned
                else:
                    normalized_coverage[str(metric)] = stats
            normalized["metric_coverage"] = normalized_coverage
        return cls.model_validate(normalized)


def get_batch_report_json_schema() -> dict[str, object]:
    """Return JSON Schema for the batch report contract."""

    return cast(dict[str, object], BatchRunSummary.model_json_schema())


def validate_batch_report(payload: dict[str, object]) -> dict[str, object]:
    """Validate and normalize a batch report payload."""

    return BatchRunSummary.from_report_dict(payload).to_report_dict()


__all__ = [
    "BATCH_REPORT_SCHEMA_VERSION",
    "BatchResultStatus",
    "BatchFailureCode",
    "BatchRunSummary",
    "MetricCoverageStat",
    "SkipReason",
    "TickerBatchResult",
    "ValidationError",
    "get_batch_report_json_schema",
    "validate_batch_report",
]
