"""Canonical metric names and source tag mappings for SEC parsing."""

from typing import Literal

MetricName = Literal["revenue", "net_income"]
TARGET_METRICS: tuple[MetricName, ...] = ("revenue", "net_income")

CANONICAL_METRIC_ALIASES: dict[MetricName, tuple[str, ...]] = {
    "revenue": (
        "Revenue",
        "Revenues",
        "SalesRevenueNet",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
    ),
    "net_income": ("NetIncomeLoss",),
}

PREFERRED_METRIC_TAG: dict[MetricName, str] = {
    "revenue": "Revenues",
    "net_income": "NetIncomeLoss",
}
