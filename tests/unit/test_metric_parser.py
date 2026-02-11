"""Unit tests for canonical metric parser behavior."""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest

from sec_scraper.parsers.metric_parser import (
    parse_canonical_metrics,
    summarize_metric_candidates,
    summarize_metric_presence,
    validate_metrics_against_payload,
)


def test_parse_canonical_metrics_prefers_preferred_tag_and_decimals() -> None:
    """Parser should choose preferred alias row for the same metric-period pair."""

    payload = {
        "facts": [
            {
                "concept": "us-gaap:Revenue",
                "numeric_value": "1000",
                "unit": "USD",
                "period_end": "2024-12-31",
                "period_start": "2024-01-01",
                "context_id": "ctx_alt",
                "decimals": None,
            },
            {
                "concept": "us-gaap:Revenues",
                "numeric_value": "1000",
                "unit": "USD",
                "period_end": "2024-12-31",
                "period_start": "2024-01-01",
                "context_id": "ctx_pref",
                "decimals": -6,
                "fiscal_year": 2024,
                "fiscal_period": "FY",
            },
        ]
    }

    parsed = parse_canonical_metrics(payload)

    assert len(parsed) == 1
    assert parsed[0].metric == "revenue"
    assert parsed[0].source_tag == "Revenues"
    assert parsed[0].value == Decimal("1000")
    assert parsed[0].period_end == date(2024, 12, 31)
    assert parsed[0].decimals == -6
    assert parsed[0].fiscal_year == 2024
    assert parsed[0].fiscal_period == "FY"


def test_parse_canonical_metrics_ignores_non_usd_and_invalid_values() -> None:
    """Parser should keep only USD numeric facts for supported canonical metrics."""

    payload = {
        "facts": [
            {
                "concept": "us-gaap:NetIncomeLoss",
                "numeric_value": "500",
                "unit": "EUR",
                "period_end": "2024-12-31",
                "context_id": "ctx_eur",
            },
            {
                "concept": "us-gaap:NetIncomeLoss",
                "numeric_value": "not-a-number",
                "unit": "USD",
                "period_end": "2024-12-31",
                "context_id": "ctx_bad",
            },
            {
                "concept": "us-gaap:NetIncomeLoss",
                "numeric_value": "750",
                "unit": "USD",
                "period_end": "2024-12-31",
                "context_id": "ctx_ok",
            },
        ]
    }

    parsed = parse_canonical_metrics(payload)

    assert len(parsed) == 1
    assert parsed[0].metric == "net_income"
    assert parsed[0].value == Decimal("750")


def test_validate_metrics_against_payload_raises_for_mismatch() -> None:
    """Validation should fail when a parsed metric cannot be matched to source facts."""

    payload = {
        "facts": [
            {
                "concept": "us-gaap:Revenues",
                "numeric_value": "1000",
                "unit": "USD",
                "period_end": "2024-12-31",
                "context_id": "ctx_revenue",
            },
        ]
    }
    parsed = parse_canonical_metrics(payload)
    mismatched_metric = parsed[0].__class__(
        metric=parsed[0].metric,
        value=Decimal("1001"),
        unit=parsed[0].unit,
        period_start=parsed[0].period_start,
        period_end=parsed[0].period_end,
        context_id=parsed[0].context_id,
        source_tag=parsed[0].source_tag,
        decimals=parsed[0].decimals,
        fiscal_year=parsed[0].fiscal_year,
        fiscal_period=parsed[0].fiscal_period,
    )

    with pytest.raises(ValueError, match="Parsed metric does not match source facts"):
        validate_metrics_against_payload([mismatched_metric], payload)


def test_summarize_metric_presence_marks_parsed_metrics() -> None:
    """Coverage helper should mark each canonical metric present/absent."""

    payload = {
        "facts": [
            {
                "concept": "us-gaap:Revenues",
                "numeric_value": "1000",
                "unit": "USD",
                "period_end": "2024-12-31",
                "context_id": "ctx_revenue",
            }
        ]
    }

    parsed = parse_canonical_metrics(payload)
    presence = summarize_metric_presence(parsed)

    assert presence["revenue"] is True
    assert presence["net_income"] is False


def test_summarize_metric_candidates_counts_alias_hits() -> None:
    """Candidate helper should count alias hits before final metric selection."""

    payload = {
        "facts": [
            {"concept": "us-gaap:Revenue", "period_end": "2024-12-31", "unit": "USD"},
            {"concept": "us-gaap:Revenues", "period_end": "2024-12-31", "unit": "USD"},
            {"concept": "us-gaap:NetIncomeLoss", "period_end": "2024-12-31", "unit": "USD"},
            {"concept": "us-gaap:Assets", "period_end": "2024-12-31", "unit": "USD"},
        ]
    }

    counts = summarize_metric_candidates(payload)

    assert counts["revenue"] == 2
    assert counts["net_income"] == 1
