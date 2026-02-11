"""Streamlit dashboard for exploratory metric trends."""

from __future__ import annotations

import logging
from collections.abc import Sequence
from decimal import Decimal

import pandas as pd  # type: ignore[import-untyped]
import plotly.express as px  # type: ignore[import-untyped]
import streamlit as st
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from sec_scraper.config.logging import configure_logging
from sec_scraper.config.settings import get_settings
from sec_scraper.domain.filings import CompanyMetricOption, MetricHistoryRow
from sec_scraper.domain.metrics import MetricName
from sec_scraper.storage import create_engine_from_settings, create_session_factory
from sec_scraper.storage.repositories import MetricQueryRepository

logger = logging.getLogger(__name__)


def main() -> None:
    """Run the Streamlit dashboard with configured storage settings."""

    settings = get_settings()
    configure_logging(settings.log_level)

    engine = create_engine_from_settings(settings)
    session_factory = create_session_factory(engine)
    try:
        render_dashboard(session_factory=session_factory, database_url=settings.database_url)
    finally:
        engine.dispose()


def render_dashboard(*, session_factory: sessionmaker[Session], database_url: str) -> None:
    """Render selector controls and metric trend output."""

    st.set_page_config(page_title="SEC Metric Explorer", layout="wide")
    st.title("SEC Metric Explorer")
    st.caption("Curated latest-wins metric history for exploratory analysis.")

    with session_factory() as session:
        repo = MetricQueryRepository(session)
        try:
            company_options = _load_company_options_cached(database_url=database_url, _repo=repo)
        except SQLAlchemyError:
            logger.exception("dashboard_company_options_failed")
            st.error("Unable to query company options from the configured database.")
            return

        if not company_options:
            st.info(
                "No metric data is available yet. Run fixture or live ingestion first "
                "(for example `make ingest-fixture`)."
            )
            return

        company_option_by_label = {
            _format_company_option(option): option for option in company_options
        }
        selected_company_label = st.selectbox(
            "Ticker",
            options=list(company_option_by_label.keys()),
            index=0,
            key="ticker_select",
        )
        selected_company = company_option_by_label[selected_company_label]

        try:
            metric_options = _load_metric_options_cached(
                database_url=database_url,
                company_cik=selected_company.cik,
                _repo=repo,
            )
        except SQLAlchemyError:
            logger.exception("dashboard_metric_options_failed company_cik=%s", selected_company.cik)
            st.error("Unable to query metric options for the selected company.")
            return

        if not metric_options:
            st.info(f"No canonical metrics are available for {selected_company.ticker}.")
            return

        selected_metric = st.selectbox(
            "Metric",
            options=metric_options,
            index=0,
            format_func=_format_metric_name,
            key="metric_select",
        )

        try:
            rows = _load_metric_history_cached(
                database_url=database_url,
                company_cik=selected_company.cik,
                metric=selected_metric,
                _repo=repo,
            )
        except SQLAlchemyError:
            logger.exception(
                "dashboard_metric_history_failed company_cik=%s metric=%s",
                selected_company.cik,
                selected_metric,
            )
            st.error("Unable to query metric history for the selected filters.")
            return

        if not rows:
            st.info(
                "No resolved metric history was found for the selected filters. "
                "Try a different ticker or metric."
            )
            return

        trend_frame = _build_trend_frame(rows=rows)
        figure = px.line(
            trend_frame,
            x="period_end",
            y="value",
            markers=True,
            title=f"{selected_company.ticker} {_format_metric_name(selected_metric)} Trend",
            labels={"period_end": "Period End", "value": "Value"},
        )
        figure.update_layout(xaxis_title="Period End", yaxis_title="Value")
        figure.update_traces(
            customdata=trend_frame[["display_value"]].to_numpy(),
            hovertemplate="Period End=%{x}<br>Value=%{customdata[0]}<extra></extra>",
        )

        st.subheader("Trend")
        st.plotly_chart(figure, width="stretch")

        st.subheader("Resolved History")
        st.dataframe(_build_table_frame(rows=rows), width="stretch", hide_index=True)


@st.cache_data(ttl=60)
def _load_company_options_cached(
    *, database_url: str, _repo: MetricQueryRepository
) -> list[CompanyMetricOption]:
    """Load company selector options with short-lived cache per database URL."""

    del database_url
    return _repo.list_companies_with_metric_data()


@st.cache_data(ttl=60)
def _load_metric_options_cached(
    *,
    database_url: str,
    company_cik: str,
    _repo: MetricQueryRepository,
) -> list[MetricName]:
    """Load metric selector options with short-lived cache per company."""

    del database_url
    return _repo.list_available_metrics_for_company(company_cik)


@st.cache_data(ttl=60)
def _load_metric_history_cached(
    *,
    database_url: str,
    company_cik: str,
    metric: MetricName,
    _repo: MetricQueryRepository,
) -> list[MetricHistoryRow]:
    """Load resolved metric history with short-lived cache per filter tuple."""

    del database_url
    return _repo.get_metric_history(company_cik=company_cik, metric=metric)


def _format_company_option(option: CompanyMetricOption) -> str:
    return f"{option.ticker} ({option.name})"


def _format_metric_name(metric: MetricName) -> str:
    return metric.replace("_", " ").title()


def _build_trend_frame(rows: Sequence[MetricHistoryRow]) -> pd.DataFrame:
    return pd.DataFrame(
        {
            "period_end": [row.period_end for row in rows],
            "value": [float(row.value) for row in rows],
            "display_value": [_format_compact_value(row.value, row.unit) for row in rows],
        }
    )


def _build_table_frame(rows: Sequence[MetricHistoryRow]) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "period_end": row.period_end.isoformat(),
                "value": _format_table_value(row.value, row.unit),
                "unit": row.unit,
                "fiscal_year": row.fiscal_year,
                "fiscal_period": row.fiscal_period,
                "filing_date": row.filing_date.isoformat(),
                "accepted_at": row.accepted_at.isoformat() if row.accepted_at else None,
                "accession_number": row.accession_number,
                "context_id": row.context_id,
            }
            for row in rows
        ]
    )


def _format_table_value(value: Decimal, unit: str) -> str:
    if unit != "USD":
        return str(value)
    sign = "-" if value < 0 else ""
    absolute = abs(value)
    if absolute == absolute.to_integral_value():
        return f"{sign}${absolute:,.0f}"
    return f"{sign}${absolute:,.2f}"


def _format_compact_value(value: Decimal, unit: str) -> str:
    if unit != "USD":
        return str(value)
    sign = "-" if value < 0 else ""
    absolute = abs(value)
    for divisor, suffix in (
        (Decimal("1000000000000"), "T"),
        (Decimal("1000000000"), "B"),
        (Decimal("1000000"), "M"),
        (Decimal("1000"), "K"),
    ):
        if absolute >= divisor:
            scaled = absolute / divisor
            return f"{sign}${scaled:.1f}{suffix}"
    if absolute == absolute.to_integral_value():
        return f"{sign}${absolute:,.0f}"
    return f"{sign}${absolute:,.2f}"


if __name__ == "__main__":
    main()
