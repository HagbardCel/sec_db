"""SQLAlchemy models for normalized SEC filing and fact storage.

Schema intent:
- Keep registrant identity (`Company`) stable via CIK.
- Track each raw filing once (`Filing`) via unique accession number.
- Store normalized numeric facts (`FinancialFact`) with enough context to make
  ingestion idempotent and audit-friendly.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from sec_scraper.storage.base import Base


class Company(Base):
    """SEC registrant identity keyed by CIK.

    CIK is immutable and used as the canonical company key. Ticker is unique but
    may change over time, so downstream joins should prefer CIK.
    """

    __tablename__ = "companies"

    cik: Mapped[str] = mapped_column(String(10), primary_key=True)
    ticker: Mapped[str] = mapped_column(String(10), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    industry: Mapped[str | None] = mapped_column(String(100), nullable=True)

    filings: Mapped[list[Filing]] = relationship(
        back_populates="company",
        cascade="all, delete-orphan",
    )
    facts: Mapped[list[FinancialFact]] = relationship(back_populates="company")


class Filing(Base):
    """One SEC filing document for a company.

    `accession_number` is globally unique and represents the immutable source
    filing artifact. We persist form/date metadata for selection and auditing.
    """

    __tablename__ = "filings"
    __table_args__ = (
        UniqueConstraint("accession_number", name="uq_filings_accession_number"),
        Index("ix_filings_company_cik_filing_date", "company_cik", "filing_date"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    company_cik: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("companies.cik", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    accession_number: Mapped[str] = mapped_column(String(32), nullable=False)
    form_type: Mapped[str] = mapped_column(String(16), nullable=False)
    filing_date: Mapped[date] = mapped_column(Date, nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    report_period_end: Mapped[date | None] = mapped_column(Date, nullable=True)
    source_path: Mapped[str | None] = mapped_column(String(512), nullable=True)

    company: Mapped[Company] = relationship(back_populates="filings")
    facts: Mapped[list[FinancialFact]] = relationship(
        back_populates="filing",
        cascade="all, delete-orphan",
    )


class FinancialFact(Base):
    """Normalized financial metric extracted from filing XBRL data.

    The uniqueness constraint captures period, metric, filing, and unit context,
    enabling idempotent re-processing of the same filing while preserving
    restatement history across amended filings.
    """

    __tablename__ = "financial_facts"
    __table_args__ = (
        UniqueConstraint(
            "company_cik",
            "metric",
            "period_end",
            "accession_number",
            "unit",
            "context_id",
            name="uq_financial_facts_idempotent",
        ),
        Index(
            "ix_financial_facts_company_metric_period_end",
            "company_cik",
            "metric",
            "period_end",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    filing_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("filings.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    company_cik: Mapped[str] = mapped_column(
        String(10),
        ForeignKey("companies.cik", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    accession_number: Mapped[str] = mapped_column(String(32), nullable=False)

    period_start: Mapped[date | None] = mapped_column(Date, nullable=True)
    period_end: Mapped[date] = mapped_column(Date, nullable=False)
    fiscal_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    fiscal_period: Mapped[str | None] = mapped_column(String(10), nullable=True)

    metric: Mapped[str] = mapped_column(String(64), nullable=False)
    value: Mapped[Decimal] = mapped_column(Numeric(24, 6), nullable=False)
    unit: Mapped[str] = mapped_column(String(20), nullable=False)
    decimals: Mapped[int | None] = mapped_column(Integer, nullable=True)

    # `context_id` defaults to empty string so uniqueness works consistently.
    context_id: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        server_default=text("''"),
    )

    filing: Mapped[Filing] = relationship(back_populates="facts")
    company: Mapped[Company] = relationship(back_populates="facts")
