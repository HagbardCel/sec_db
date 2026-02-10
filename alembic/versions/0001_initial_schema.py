"""Create initial SEC scraper schema.

Revision ID: 0001_initial_schema
Revises: None
Create Date: 2026-02-10 14:00:00
"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op
import sqlalchemy as sa

# revision identifiers, used by Alembic.
revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Apply schema upgrades."""

    op.create_table(
        "companies",
        sa.Column("cik", sa.String(length=10), nullable=False),
        sa.Column("ticker", sa.String(length=10), nullable=False),
        sa.Column("name", sa.String(length=255), nullable=False),
        sa.Column("industry", sa.String(length=100), nullable=True),
        sa.PrimaryKeyConstraint("cik", name=op.f("pk_companies")),
    )
    op.create_index(op.f("ix_companies_ticker"), "companies", ["ticker"], unique=True)

    op.create_table(
        "filings",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("company_cik", sa.String(length=10), nullable=False),
        sa.Column("accession_number", sa.String(length=32), nullable=False),
        sa.Column("form_type", sa.String(length=16), nullable=False),
        sa.Column("filing_date", sa.Date(), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("report_period_end", sa.Date(), nullable=True),
        sa.Column("source_path", sa.String(length=512), nullable=True),
        sa.ForeignKeyConstraint(
            ["company_cik"],
            ["companies.cik"],
            name=op.f("fk_filings_company_cik_companies"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_filings")),
        sa.UniqueConstraint("accession_number", name="uq_filings_accession_number"),
    )
    op.create_index(op.f("ix_filings_company_cik"), "filings", ["company_cik"], unique=False)
    op.create_index(
        "ix_filings_company_cik_filing_date",
        "filings",
        ["company_cik", "filing_date"],
        unique=False,
    )

    op.create_table(
        "financial_facts",
        sa.Column("id", sa.Integer(), nullable=False),
        sa.Column("filing_id", sa.Integer(), nullable=False),
        sa.Column("company_cik", sa.String(length=10), nullable=False),
        sa.Column("accession_number", sa.String(length=32), nullable=False),
        sa.Column("period_start", sa.Date(), nullable=True),
        sa.Column("period_end", sa.Date(), nullable=False),
        sa.Column("fiscal_year", sa.Integer(), nullable=True),
        sa.Column("fiscal_period", sa.String(length=10), nullable=True),
        sa.Column("metric", sa.String(length=64), nullable=False),
        sa.Column("value", sa.Numeric(precision=24, scale=6), nullable=False),
        sa.Column("unit", sa.String(length=20), nullable=False),
        sa.Column("decimals", sa.Integer(), nullable=True),
        sa.Column("context_id", sa.String(length=128), server_default=sa.text("''"), nullable=False),
        sa.ForeignKeyConstraint(
            ["company_cik"],
            ["companies.cik"],
            name=op.f("fk_financial_facts_company_cik_companies"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["filing_id"],
            ["filings.id"],
            name=op.f("fk_financial_facts_filing_id_filings"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_financial_facts")),
        sa.UniqueConstraint(
            "company_cik",
            "metric",
            "period_end",
            "accession_number",
            "unit",
            "context_id",
            name="uq_financial_facts_idempotent",
        ),
    )
    op.create_index(
        op.f("ix_financial_facts_filing_id"),
        "financial_facts",
        ["filing_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_financial_facts_company_cik"),
        "financial_facts",
        ["company_cik"],
        unique=False,
    )
    op.create_index(
        "ix_financial_facts_company_metric_period_end",
        "financial_facts",
        ["company_cik", "metric", "period_end"],
        unique=False,
    )


def downgrade() -> None:
    """Revert schema upgrades."""

    op.drop_index("ix_financial_facts_company_metric_period_end", table_name="financial_facts")
    op.drop_index(op.f("ix_financial_facts_company_cik"), table_name="financial_facts")
    op.drop_index(op.f("ix_financial_facts_filing_id"), table_name="financial_facts")
    op.drop_table("financial_facts")

    op.drop_index("ix_filings_company_cik_filing_date", table_name="filings")
    op.drop_index(op.f("ix_filings_company_cik"), table_name="filings")
    op.drop_table("filings")

    op.drop_index(op.f("ix_companies_ticker"), table_name="companies")
    op.drop_table("companies")
