"""Parse canonical metrics from raw SEC filing fact payloads."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from typing import cast

from sec_scraper.domain.filings import MetricFact
from sec_scraper.domain.metrics import (
    CANONICAL_METRIC_ALIASES,
    PREFERRED_METRIC_TAG,
    TARGET_METRICS,
    MetricName,
)


@dataclass(frozen=True, slots=True)
class _MetricCandidate:
    metric: MetricName
    source_tag: str
    value: Decimal
    unit: str
    period_start: date | None
    period_end: date
    context_id: str
    decimals: int | None
    fiscal_year: int | None
    fiscal_period: str | None
    row_index: int


def parse_canonical_metrics(payload: dict[str, object]) -> list[MetricFact]:
    """Extract canonical metric facts from raw filing payload rows."""

    rows = _get_fact_rows(payload)
    selected: dict[tuple[MetricName, date], _MetricCandidate] = {}

    for row_index, row in enumerate(rows):
        concept_tag = _extract_concept_tag(row.get("concept"))
        if concept_tag is None:
            continue

        metric_name = _match_metric(concept_tag)
        if metric_name is None:
            continue

        unit = _extract_unit(row.get("unit"))
        if not _is_usd_unit(unit):
            continue

        period_end = _coerce_date(row.get("period_end"))
        if period_end is None:
            continue

        value = _coerce_decimal(row.get("numeric_value"))
        if value is None:
            value = _coerce_decimal(row.get("value"))
        if value is None:
            continue

        candidate = _MetricCandidate(
            metric=metric_name,
            source_tag=concept_tag,
            value=value,
            unit="USD",
            period_start=_coerce_date(row.get("period_start")),
            period_end=period_end,
            context_id=_coerce_text(row.get("context_id")) or "",
            decimals=_coerce_int(row.get("decimals")),
            fiscal_year=_coerce_int(row.get("fiscal_year")),
            fiscal_period=_coerce_text(row.get("fiscal_period")),
            row_index=row_index,
        )
        key = (candidate.metric, candidate.period_end)
        existing = selected.get(key)
        if existing is None or _rank_candidate(candidate) > _rank_candidate(existing):
            selected[key] = candidate

    results = [
        MetricFact(
            metric=item.metric,
            value=item.value,
            unit=item.unit,
            period_start=item.period_start,
            period_end=item.period_end,
            context_id=item.context_id,
            source_tag=item.source_tag,
            decimals=item.decimals,
            fiscal_year=item.fiscal_year,
            fiscal_period=item.fiscal_period,
        )
        for item in selected.values()
    ]
    return sorted(results, key=lambda item: (item.metric, item.period_end))


def validate_metrics_against_payload(metrics: list[MetricFact], payload: dict[str, object]) -> None:
    """Ensure every parsed metric can be matched back to raw source facts."""

    rows = _get_fact_rows(payload)
    for metric in metrics:
        match_found = False
        for row in rows:
            concept_tag = _extract_concept_tag(row.get("concept"))
            if concept_tag != metric.source_tag:
                continue
            if _coerce_date(row.get("period_end")) != metric.period_end:
                continue
            if not _is_usd_unit(_extract_unit(row.get("unit"))):
                continue

            candidate_value = _coerce_decimal(row.get("numeric_value"))
            if candidate_value is None:
                candidate_value = _coerce_decimal(row.get("value"))
            if candidate_value == metric.value:
                match_found = True
                break

        if not match_found:
            raise ValueError(
                "Parsed metric does not match source facts: "
                f"metric={metric.metric}, source_tag={metric.source_tag}, "
                f"period_end={metric.period_end.isoformat()}, value={metric.value}"
            )


def summarize_metric_presence(metrics: Sequence[MetricFact]) -> dict[MetricName, bool]:
    """Return whether each canonical metric is present in parsed filing output."""

    presence: dict[MetricName, bool] = {metric: False for metric in TARGET_METRICS}
    for metric in metrics:
        presence[metric.metric] = True
    return presence


def summarize_metric_candidates(payload: dict[str, object]) -> dict[MetricName, int]:
    """Return alias-hit counts for each canonical metric in raw payload rows."""

    rows = _get_fact_rows(payload)
    counts: dict[MetricName, int] = {metric: 0 for metric in TARGET_METRICS}
    for row in rows:
        concept_tag = _extract_concept_tag(row.get("concept"))
        if concept_tag is None:
            continue
        metric_name = _match_metric(concept_tag)
        if metric_name is None:
            continue
        counts[metric_name] += 1
    return counts


def _get_fact_rows(payload: dict[str, object]) -> list[Mapping[str, object]]:
    facts_obj = payload.get("facts")
    if not isinstance(facts_obj, list):
        raise ValueError("Payload is missing 'facts' list.")

    rows: list[Mapping[str, object]] = []
    for row in facts_obj:
        if not isinstance(row, Mapping):
            raise ValueError("Payload facts must be mapping objects.")
        rows.append(cast(Mapping[str, object], row))
    return rows


def _match_metric(concept_tag: str) -> MetricName | None:
    for metric_name, aliases in CANONICAL_METRIC_ALIASES.items():
        if concept_tag in aliases:
            return metric_name
    return None


def _rank_candidate(candidate: _MetricCandidate) -> tuple[int, int, int, int]:
    preferred_tag = PREFERRED_METRIC_TAG[candidate.metric]
    return (
        int(candidate.source_tag == preferred_tag),
        int(candidate.decimals is not None),
        int(bool(candidate.context_id)),
        candidate.row_index,
    )


def _extract_concept_tag(concept: object) -> str | None:
    text = _coerce_text(concept)
    if text is None:
        return None
    trimmed = text.split(":")[-1]
    return trimmed.split("_")[-1]


def _extract_unit(unit: object) -> str:
    text = _coerce_text(unit)
    if text is None:
        return ""
    return text.upper()


def _is_usd_unit(unit: str) -> bool:
    return "USD" in unit or "MONETARY" in unit


def _coerce_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _coerce_int(value: object) -> int | None:
    if value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    text = _coerce_text(value)
    if text is None:
        return None
    try:
        return int(text)
    except ValueError:
        return None


def _coerce_decimal(value: object) -> Decimal | None:
    if value is None:
        return None
    if isinstance(value, Decimal):
        return value
    if isinstance(value, int):
        return Decimal(value)
    if isinstance(value, float):
        return Decimal(str(value))
    text = _coerce_text(value)
    if text is None:
        return None
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation:
        return None


def _coerce_date(value: object) -> date | None:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    text = _coerce_text(value)
    if text is None:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None
