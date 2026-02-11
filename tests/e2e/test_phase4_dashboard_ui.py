"""UI-level Streamlit tests for Phase 4 dashboard interactions."""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from streamlit.testing.v1 import AppTest

from sec_scraper.config.settings import get_settings
from sec_scraper.storage import Base, create_session_factory
from sec_scraper.storage.models import Company, Filing, FinancialFact


@pytest.fixture(autouse=True)
def _reset_settings_cache() -> None:
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_dashboard_ui_supports_multi_ticker_selection(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Ticker selection should change rendered metric history output."""

    database_url = f"sqlite:///{tmp_path / 'phase4_dashboard_ui.sqlite'}"
    _seed_ui_database(
        database_url=database_url,
        rows=[
            ("0000320193", "AAPL", "Apple Inc.", "0000320193-24-000123", "391035000000"),
            ("0000789019", "MSFT", "Microsoft Corporation", "0000789019-24-000456", "245122000000"),
        ],
    )

    monkeypatch.setenv("SEC_SCRAPER_DATABASE_URL", database_url)

    app = AppTest.from_file("src/sec_scraper/dashboard/app.py")
    app.run()

    assert [box.label for box in app.selectbox] == ["Ticker", "Metric"]
    assert len(app.get("plotly_chart")) == 1
    assert len(app.dataframe) == 1

    first_value = app.dataframe[0].value["value"].iloc[0]
    assert first_value == "$391,035,000,000"

    app.selectbox(key="ticker_select").select_index(1)
    app.run()

    second_value = app.dataframe[0].value["value"].iloc[0]
    assert second_value == "$245,122,000,000"
    assert second_value != first_value


def test_dashboard_ui_empty_state_without_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Dashboard should show an informative message when no facts exist."""

    database_url = f"sqlite:///{tmp_path / 'phase4_dashboard_empty_ui.sqlite'}"
    _seed_ui_database(database_url=database_url, rows=[])

    monkeypatch.setenv("SEC_SCRAPER_DATABASE_URL", database_url)

    app = AppTest.from_file("src/sec_scraper/dashboard/app.py")
    app.run()

    assert len(app.selectbox) == 0
    assert len(app.info) == 1
    assert "No metric data is available yet" in app.info[0].value


def _seed_ui_database(
    *,
    database_url: str,
    rows: list[tuple[str, str, str, str, str]],
) -> None:
    engine = create_engine(database_url)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    try:
        with session_factory() as session:
            for cik, ticker, name, accession_number, revenue in rows:
                session.add(Company(cik=cik, ticker=ticker, name=name))
                session.flush()

                filing = Filing(
                    company_cik=cik,
                    accession_number=accession_number,
                    form_type="10-K",
                    filing_date=date(2024, 11, 1),
                    accepted_at=datetime(2024, 11, 1, 13, 0, 0),
                    report_period_end=date(2024, 9, 28),
                    source_path=f"data/raw/{cik}/{accession_number}/facts.json",
                )
                session.add(filing)
                session.flush()

                session.add(
                    FinancialFact(
                        filing_id=filing.id,
                        company_cik=cik,
                        accession_number=accession_number,
                        period_start=date(2023, 10, 1),
                        period_end=date(2024, 9, 28),
                        fiscal_year=2024,
                        fiscal_period="FY",
                        metric="revenue",
                        value=Decimal(revenue),
                        unit="USD",
                        decimals=-6,
                        context_id="ctx_revenue",
                    )
                )
            session.commit()
    finally:
        engine.dispose()
