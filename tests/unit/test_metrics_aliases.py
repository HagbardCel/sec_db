"""Unit tests for canonical metric alias mappings."""

from __future__ import annotations

from decimal import Decimal

from sec_scraper.parsers.metric_parser import parse_canonical_metrics


def test_revenue_from_contract_alias_maps_to_revenue() -> None:
    """RevenueFromContractWithCustomer... should map to canonical revenue."""

    payload = {
        "facts": [
            {
                "concept": "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
                "numeric_value": "123456789",
                "value": "123456789",
                "unit": "USD",
                "period_start": "2024-01-01",
                "period_end": "2024-12-31",
                "context_id": "ctx_rev_contract",
                "decimals": -6,
            }
        ]
    }

    parsed = parse_canonical_metrics(payload=payload)

    assert len(parsed) == 1
    assert parsed[0].metric == "revenue"
    assert parsed[0].source_tag == "RevenueFromContractWithCustomerExcludingAssessedTax"
    assert parsed[0].value == Decimal("123456789")
