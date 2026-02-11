"""Read-side repository for metric history and latest-value resolution."""

from __future__ import annotations

from typing import cast

from sqlalchemy import Select, case, func, select
from sqlalchemy.orm import Session

from sec_scraper.domain.filings import CompanyMetricOption, MetricHistoryRow
from sec_scraper.domain.metrics import TARGET_METRICS, MetricName
from sec_scraper.storage.models import Company, Filing, FinancialFact


class MetricQueryRepository:
    """Read-only queries for resolved financial metric timelines."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_metric_history(self, company_cik: str, metric: MetricName) -> list[MetricHistoryRow]:
        """Return latest filing value per period for one metric."""

        return self.get_latest_metrics_for_periods(company_cik=company_cik, metric=metric)

    def list_companies_with_metric_data(self) -> list[CompanyMetricOption]:
        """Return companies that currently have at least one stored metric row."""

        stmt = (
            select(
                Company.cik.label("cik"),
                Company.ticker.label("ticker"),
                Company.name.label("name"),
            )
            .join(FinancialFact, FinancialFact.company_cik == Company.cik)
            .group_by(Company.cik, Company.ticker, Company.name)
            .order_by(Company.ticker.asc(), Company.cik.asc())
        )
        rows = self._session.execute(stmt).all()
        return [
            CompanyMetricOption(
                cik=str(row.cik),
                ticker=str(row.ticker),
                name=str(row.name),
            )
            for row in rows
        ]

    def list_available_metrics_for_company(self, company_cik: str) -> list[MetricName]:
        """Return canonical metrics available for one company, sorted alphabetically."""

        stmt = (
            select(FinancialFact.metric)
            .where(FinancialFact.company_cik == company_cik)
            .where(FinancialFact.metric.in_(TARGET_METRICS))
            .distinct()
            .order_by(FinancialFact.metric.asc())
        )
        rows = self._session.execute(stmt).scalars().all()
        return [cast(MetricName, row) for row in rows]

    def get_latest_metrics_for_periods(
        self,
        company_cik: str,
        metric: MetricName | None = None,
    ) -> list[MetricHistoryRow]:
        """Return latest filing-backed values for each metric-period key."""

        ranked_subquery = self._build_ranked_subquery(
            company_cik=company_cik, metric=metric
        ).subquery()
        stmt = (
            select(ranked_subquery)
            .where(ranked_subquery.c.rank == 1)
            .order_by(ranked_subquery.c.metric.asc(), ranked_subquery.c.period_end.asc())
        )
        rows = self._session.execute(stmt).all()

        return [
            MetricHistoryRow(
                company_cik=str(row.company_cik),
                metric=cast(MetricName, row.metric),
                value=row.value,
                unit=str(row.unit),
                period_start=row.period_start,
                period_end=row.period_end,
                fiscal_year=row.fiscal_year,
                fiscal_period=row.fiscal_period,
                accession_number=str(row.accession_number),
                context_id=str(row.context_id),
                filing_date=row.filing_date,
                accepted_at=row.accepted_at,
            )
            for row in rows
        ]

    def _build_ranked_subquery(
        self,
        *,
        company_cik: str,
        metric: MetricName | None,
    ) -> Select[tuple[object, ...]]:
        accepted_at_is_null = case((Filing.accepted_at.is_(None), 1), else_=0)
        rank_column = func.row_number().over(
            partition_by=(FinancialFact.metric, FinancialFact.period_end),
            order_by=(
                accepted_at_is_null.asc(),
                Filing.accepted_at.desc(),
                Filing.filing_date.desc(),
                FinancialFact.accession_number.desc(),
                FinancialFact.id.desc(),
            ),
        )

        stmt = (
            select(
                FinancialFact.company_cik.label("company_cik"),
                FinancialFact.metric.label("metric"),
                FinancialFact.value.label("value"),
                FinancialFact.unit.label("unit"),
                FinancialFact.period_start.label("period_start"),
                FinancialFact.period_end.label("period_end"),
                FinancialFact.fiscal_year.label("fiscal_year"),
                FinancialFact.fiscal_period.label("fiscal_period"),
                FinancialFact.accession_number.label("accession_number"),
                FinancialFact.context_id.label("context_id"),
                Filing.filing_date.label("filing_date"),
                Filing.accepted_at.label("accepted_at"),
                rank_column.label("rank"),
            )
            .join(Filing, Filing.id == FinancialFact.filing_id)
            .where(FinancialFact.company_cik == company_cik)
        )
        if metric is not None:
            stmt = stmt.where(FinancialFact.metric == metric)
        return stmt
