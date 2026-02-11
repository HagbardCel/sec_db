"""Unit tests for constituent provider adapters."""

from __future__ import annotations

import json
from pathlib import Path

from sec_scraper.collectors.constituents import (
    CuratedSubsetProvider,
    FallbackConstituentProvider,
    SecCompanyTickersProvider,
)
from sec_scraper.config.settings import Settings
from sec_scraper.domain.constituents import Constituent


def test_curated_subset_provider_normalizes_rows(tmp_path: Path) -> None:
    """Curated provider should uppercase tickers and zero-pad CIK values."""

    csv_path = tmp_path / "subset.csv"
    csv_path.write_text(
        "ticker,cik,name,as_of\n"
        "aapl,320193,Apple Inc.,2026-02-10T00:00:00Z\n"
        "msft,789019,Microsoft Corporation,\n"
        "AAPL,320193,Apple Inc. Duplicate,\n",
        encoding="utf-8",
    )

    rows = CuratedSubsetProvider(path=csv_path).get_constituents()

    assert [row.ticker for row in rows] == ["AAPL", "MSFT"]
    assert [row.cik for row in rows] == ["0000320193", "0000789019"]
    assert rows[0].source == "curated_subset"
    assert rows[0].as_of is not None


def test_sec_company_tickers_provider_parses_response(monkeypatch) -> None:
    """SEC provider should normalize JSON entries into constituent rows."""

    payload = {
        "0": {"cik_str": 320193, "ticker": "aapl", "title": "Apple Inc."},
        "1": {"cik_str": "789019", "ticker": "MSFT", "title": "Microsoft Corporation"},
    }

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
            return None

        def read(self) -> bytes:
            return json.dumps(payload).encode("utf-8")

    def _fake_urlopen(request, timeout: float):  # noqa: ANN001
        headers = {key.lower(): value for key, value in request.header_items()}
        assert headers["user-agent"] == "Test User test@example.com"
        assert timeout == 7.0
        return _Response()

    monkeypatch.setattr("sec_scraper.collectors.constituents.urlopen", _fake_urlopen)
    settings = Settings(sec_identity="Test User test@example.com")

    rows = SecCompanyTickersProvider(settings=settings, request_timeout_s=7.0).get_constituents()

    assert [row.ticker for row in rows] == ["AAPL", "MSFT"]
    assert rows[0].cik == "0000320193"
    assert rows[0].source == "sec_company_tickers"


def test_fallback_provider_uses_fallback_on_primary_error() -> None:
    """Fallback provider should continue when the primary source fails."""

    class _FailingProvider:
        def get_constituents(self) -> list[Constituent]:
            raise RuntimeError("primary unavailable")

    class _StaticProvider:
        def get_constituents(self) -> list[Constituent]:
            return [
                Constituent(
                    ticker="AAPL",
                    cik="0000320193",
                    name="Apple Inc.",
                    source="fallback",
                )
            ]

    rows = FallbackConstituentProvider(
        primary=_FailingProvider(),
        fallback=_StaticProvider(),
    ).get_constituents()

    assert len(rows) == 1
    assert rows[0].source == "fallback"


def test_sec_provider_retries_transient_failure(monkeypatch) -> None:
    """SEC provider should retry transient failures before succeeding."""

    payload = {"0": {"cik_str": 320193, "ticker": "AAPL", "title": "Apple Inc."}}
    calls = {"count": 0}

    class _Response:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, tb) -> None:  # noqa: ANN001
            return None

        def read(self) -> bytes:
            return json.dumps(payload).encode("utf-8")

    def _fake_urlopen(request, timeout: float):  # noqa: ANN001
        calls["count"] += 1
        if calls["count"] == 1:
            raise RuntimeError("temporary failure")
        return _Response()

    monkeypatch.setattr("sec_scraper.collectors.constituents.urlopen", _fake_urlopen)
    settings = Settings(sec_identity="Test User test@example.com")
    rows = SecCompanyTickersProvider(settings=settings, retry_attempts=2).get_constituents()

    assert calls["count"] == 2
    assert rows[0].ticker == "AAPL"
