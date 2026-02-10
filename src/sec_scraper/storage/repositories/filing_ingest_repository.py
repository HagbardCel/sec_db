"""Write-side repository for deterministic filing and fact persistence."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from sec_scraper.domain.metrics import MetricName
from sec_scraper.storage.models import Company, Filing, FinancialFact


@dataclass(frozen=True, slots=True)
class FactRecordInput:
    """Normalized fact payload used for database writes."""

    metric: MetricName
    value: Decimal
    unit: str
    period_start: date | None
    period_end: date
    context_id: str
    fiscal_year: int | None = None
    fiscal_period: str | None = None
    decimals: int | None = None


class FilingIngestRepository:
    """Transactional write operations for Phase 2 ingest."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def upsert_company(
        self,
        *,
        cik: str,
        ticker: str,
        name: str,
        industry: str | None = None,
    ) -> Company:
        """Insert or update a company row keyed by CIK."""

        company = self._session.get(Company, cik)
        if company is None:
            company = Company(cik=cik, ticker=ticker, name=name, industry=industry)
            self._session.add(company)
            self._session.flush()
            return company

        company.ticker = ticker
        company.name = name
        company.industry = industry
        self._session.flush()
        return company

    def upsert_filing(
        self,
        *,
        company_cik: str,
        accession_number: str,
        form_type: str,
        filing_date: date,
        accepted_at: datetime | None,
        report_period_end: date | None,
        source_path: str | None,
    ) -> Filing:
        """Insert or update filing metadata keyed by accession number."""

        stmt = select(Filing).where(Filing.accession_number == accession_number)
        filing = self._session.execute(stmt).scalar_one_or_none()

        if filing is None:
            filing = Filing(
                company_cik=company_cik,
                accession_number=accession_number,
                form_type=form_type,
                filing_date=filing_date,
                accepted_at=accepted_at,
                report_period_end=report_period_end,
                source_path=source_path,
            )
            self._session.add(filing)
            self._session.flush()
            return filing

        if filing.company_cik != company_cik:
            raise ValueError(
                "Existing filing company_cik mismatch for accession "
                f"{accession_number}: expected={filing.company_cik} got={company_cik}"
            )

        filing.form_type = form_type
        filing.filing_date = filing_date
        filing.accepted_at = accepted_at
        filing.report_period_end = report_period_end
        filing.source_path = source_path or filing.source_path
        self._session.flush()
        return filing

    def replace_facts_for_filing(
        self,
        *,
        filing_id: int,
        company_cik: str,
        accession_number: str,
        facts: Sequence[FactRecordInput],
    ) -> int:
        """Replace all normalized facts for one filing in a deterministic batch."""

        self._session.execute(delete(FinancialFact).where(FinancialFact.filing_id == filing_id))

        rows = [
            FinancialFact(
                filing_id=filing_id,
                company_cik=company_cik,
                accession_number=accession_number,
                period_start=fact.period_start,
                period_end=fact.period_end,
                fiscal_year=fact.fiscal_year,
                fiscal_period=fact.fiscal_period,
                metric=fact.metric,
                value=fact.value,
                unit=fact.unit,
                decimals=fact.decimals,
                context_id=fact.context_id,
            )
            for fact in facts
        ]
        self._session.add_all(rows)
        self._session.flush()
        return len(rows)
