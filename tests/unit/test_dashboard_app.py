"""Unit smoke tests for the Streamlit dashboard module."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from sec_scraper.dashboard import app as dashboard_app
from sec_scraper.storage import Base, create_session_factory
from sec_scraper.storage.models import Company, Filing, FinancialFact


class _FakeStreamlit:
    def __init__(self) -> None:
        self.info_messages: list[str] = []
        self.error_messages: list[str] = []
        self.selectbox_labels: list[str] = []
        self.selectbox_keys: list[str | None] = []
        self.plot_calls = 0
        self.table_calls = 0

    def set_page_config(self, **_: object) -> None:
        return None

    def title(self, _: str) -> None:
        return None

    def caption(self, _: str) -> None:
        return None

    def info(self, body: str) -> None:
        self.info_messages.append(body)

    def error(self, body: str) -> None:
        self.error_messages.append(body)

    def selectbox(
        self,
        label: str,
        options: Sequence[Any],
        index: int = 0,
        format_func: Callable[[Any], str] | None = None,
        key: str | None = None,
    ) -> Any:
        del format_func
        self.selectbox_labels.append(label)
        self.selectbox_keys.append(key)
        if not options:
            raise ValueError("selectbox options must not be empty")
        return options[index]

    def subheader(self, _: str) -> None:
        return None

    def plotly_chart(self, _: object, *, width: str = "content") -> None:
        del width
        self.plot_calls += 1

    def dataframe(
        self,
        _: object,
        *,
        width: str = "content",
        hide_index: bool = False,
    ) -> None:
        del width
        del hide_index
        self.table_calls += 1


def test_render_dashboard_smoke_renders_core_views(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Dashboard should render selector controls and at least one data view."""

    session_factory, engine = _build_session_factory(tmp_path=tmp_path)
    fake_streamlit = _FakeStreamlit()
    try:
        _seed_dashboard_data(session_factory=session_factory)
        monkeypatch.setattr(dashboard_app, "st", fake_streamlit)

        dashboard_app.render_dashboard(
            session_factory=session_factory,
            database_url=str(engine.url),
        )
    finally:
        engine.dispose()

    assert fake_streamlit.error_messages == []
    assert fake_streamlit.selectbox_labels == ["Ticker", "Metric"]
    assert fake_streamlit.selectbox_keys == ["ticker_select", "metric_select"]
    assert fake_streamlit.plot_calls == 1
    assert fake_streamlit.table_calls == 1


def test_render_dashboard_shows_empty_state_when_no_metric_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Dashboard should provide a clear message before any ingest has run."""

    session_factory, engine = _build_session_factory(tmp_path=tmp_path)
    fake_streamlit = _FakeStreamlit()
    try:
        monkeypatch.setattr(dashboard_app, "st", fake_streamlit)

        dashboard_app.render_dashboard(
            session_factory=session_factory,
            database_url=str(engine.url),
        )
    finally:
        engine.dispose()

    assert len(fake_streamlit.info_messages) == 1
    assert "No metric data is available yet" in fake_streamlit.info_messages[0]
    assert fake_streamlit.selectbox_labels == []
    assert fake_streamlit.plot_calls == 0
    assert fake_streamlit.table_calls == 0


def test_format_table_value_humanizes_usd() -> None:
    """USD values should render as readable currency strings."""

    assert dashboard_app._format_table_value(Decimal("391035000000"), "USD") == "$391,035,000,000"
    assert dashboard_app._format_table_value(Decimal("-1234.5"), "USD") == "-$1,234.50"
    assert dashboard_app._format_table_value(Decimal("77.2"), "shares") == "77.2"


def test_format_compact_value_humanizes_usd() -> None:
    """Compact formatting should produce readable scale suffixes for chart hover values."""

    assert dashboard_app._format_compact_value(Decimal("391035000000"), "USD") == "$391.0B"
    assert dashboard_app._format_compact_value(Decimal("-1500000"), "USD") == "-$1.5M"
    assert dashboard_app._format_compact_value(Decimal("44"), "shares") == "44"


def _build_session_factory(tmp_path: Path) -> tuple[sessionmaker[Session], Engine]:
    engine = create_engine(f"sqlite:///{tmp_path / 'dashboard_app.sqlite'}")
    Base.metadata.create_all(engine)
    return create_session_factory(engine), engine


def _seed_dashboard_data(*, session_factory: sessionmaker[Session]) -> None:
    with session_factory() as session:
        company = Company(cik="0000320193", ticker="AAPL", name="Apple Inc.")
        session.add(company)
        session.flush()

        filing = Filing(
            company_cik=company.cik,
            accession_number="0000320193-24-000123",
            form_type="10-K",
            filing_date=date(2024, 11, 1),
            accepted_at=datetime(2024, 11, 1, 13, 0, 0),
            report_period_end=date(2024, 9, 28),
            source_path="data/raw/0000320193/0000320193-24-000123/facts.json",
        )
        session.add(filing)
        session.flush()

        session.add_all(
            [
                FinancialFact(
                    filing_id=filing.id,
                    company_cik=company.cik,
                    accession_number=filing.accession_number,
                    period_start=date(2023, 10, 1),
                    period_end=date(2024, 6, 29),
                    fiscal_year=2024,
                    fiscal_period="Q3",
                    metric="revenue",
                    value=Decimal("85777000000"),
                    unit="USD",
                    decimals=-6,
                    context_id="ctx_revenue_q3",
                ),
                FinancialFact(
                    filing_id=filing.id,
                    company_cik=company.cik,
                    accession_number=filing.accession_number,
                    period_start=date(2023, 10, 1),
                    period_end=date(2024, 9, 28),
                    fiscal_year=2024,
                    fiscal_period="FY",
                    metric="revenue",
                    value=Decimal("391035000000"),
                    unit="USD",
                    decimals=-6,
                    context_id="ctx_revenue_fy",
                ),
            ]
        )
        session.commit()
