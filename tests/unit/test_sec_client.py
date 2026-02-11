"""Unit tests for SEC collector client boundary behavior."""

from __future__ import annotations

from datetime import UTC, date, datetime
from pathlib import Path

import pandas as pd
import pytest

from sec_scraper.collectors.rate_limiter import HostGlobalRateLimiter
from sec_scraper.collectors.sec_client import SecClient
from sec_scraper.config.settings import Settings


class _FakeFiling:
    def __init__(
        self,
        accession_no: str,
        cik: object,
        form: str,
        filing_date: str,
        period_of_report: str,
        accepted_at: str | None = None,
        frame: pd.DataFrame | None = None,
    ) -> None:
        self.accession_no = accession_no
        self.cik = cik
        self.form = form
        self.filing_date = filing_date
        self.period_of_report = period_of_report
        self.accepted_at = accepted_at
        self._frame = frame if frame is not None else pd.DataFrame([])

    def xbrl(self) -> object:
        frame = self._frame

        class _FakeFacts:
            def to_dataframe(self_inner) -> pd.DataFrame:
                return frame

        class _FakeXbrl:
            facts = _FakeFacts()

        return _FakeXbrl()


class _FakeFilings:
    def __init__(self, filing: _FakeFiling, edgar: _FakeEdgar) -> None:
        self._filing = filing
        self._edgar = edgar

    def latest(self, n: int = 1) -> _FakeFiling:
        assert n == 1
        self._edgar.latest_calls += 1
        if self._edgar.latest_failures_remaining > 0:
            self._edgar.latest_failures_remaining -= 1
            raise RuntimeError("transient latest failure")
        return self._filing


class _FakeCompany:
    def __init__(self, filing: _FakeFiling, edgar: _FakeEdgar) -> None:
        self._filing = filing
        self._edgar = edgar
        self.calls: list[tuple[str, object]] = []

    def get_filings(self, **kwargs: object) -> _FakeFilings:
        self.calls.append(("get_filings", kwargs))
        self._edgar.get_filings_calls += 1
        self._edgar.get_filings_kwargs_history.append(kwargs)
        if self._edgar.get_filings_failures_remaining > 0:
            self._edgar.get_filings_failures_remaining -= 1
            raise RuntimeError("transient get_filings failure")
        form_key = tuple(kwargs.get("form", []))
        filing = self._edgar.form_to_filing.get(form_key, self._filing)
        return _FakeFilings(filing, self._edgar)


class _FakeEdgar:
    def __init__(
        self,
        filing: _FakeFiling,
        *,
        form_to_filing: dict[tuple[object, ...], _FakeFiling] | None = None,
    ) -> None:
        self.identity: str | None = None
        self._filing = filing
        self.form_to_filing = form_to_filing or {}
        self.company_calls: list[str] = []
        self.get_filings_calls = 0
        self.get_filings_kwargs_history: list[object] = []
        self.latest_calls = 0
        self.get_filings_failures_remaining = 0
        self.latest_failures_remaining = 0

    def set_identity(self, value: str) -> None:
        self.identity = value

    def Company(self, ticker: str) -> _FakeCompany:  # noqa: N802 - mimics edgar API
        self.company_calls.append(ticker)
        return _FakeCompany(self._filing, self)


class _FakeRateLimiter:
    def __init__(self) -> None:
        self.calls = 0

    def wait_for_slot(self) -> None:
        self.calls += 1


def _build_settings(tmp_path: Path, identity: str) -> Settings:
    return Settings(
        sec_identity=identity,
        sec_rate_limit_rps=5.0,
        database_url="postgresql+psycopg2://user:password@localhost:5432/sec_db",
        log_level="INFO",
        raw_data_dir=tmp_path / "raw",
        sample_data_dir=tmp_path / "samples",
        sec_rate_limiter_state_file=tmp_path / "samples" / ".rate_limiter" / "state.txt",
        sec_rate_limiter_lock_file=tmp_path / "samples" / ".rate_limiter" / "lock.lock",
    )


def test_sec_client_requires_identity(tmp_path: Path) -> None:
    """Client should fail fast when SEC identity is missing."""

    settings = _build_settings(tmp_path=tmp_path, identity="   ")
    with pytest.raises(ValueError, match="SEC_SCRAPER_SEC_IDENTITY"):
        SecClient(settings=settings, edgar_module=_FakeEdgar(_FakeFiling("", 0, "", "", "")))


def test_get_latest_10k_fails_when_cik_missing(tmp_path: Path) -> None:
    """Client should fail fast if filing CIK is missing or invalid."""

    fake_filing = _FakeFiling(
        accession_no="0000320193-24-000123",
        cik=None,
        form="10-K",
        filing_date="2024-11-01",
        period_of_report="2024-09-28",
    )
    fake_edgar = _FakeEdgar(fake_filing)
    settings = _build_settings(tmp_path=tmp_path, identity="Unit Test unit@test.local")

    client = SecClient(settings=settings, edgar_module=fake_edgar)
    with pytest.raises(RuntimeError, match="CIK missing"):
        client.get_latest_10k("AAPL")


def test_get_latest_10k_falls_back_to_20f_when_10k_missing_accession(tmp_path: Path) -> None:
    """Client should use 20-F when 10-K lookup yields no accession metadata."""

    missing_10k = _FakeFiling(
        accession_no="",
        cik=901832,
        form="10-K",
        filing_date="2024-12-31",
        period_of_report="2024-12-31",
    )
    valid_20f = _FakeFiling(
        accession_no="0000901832-25-000010",
        cik=901832,
        form="20-F",
        filing_date="2025-02-20",
        period_of_report="2024-12-31",
    )
    fake_edgar = _FakeEdgar(
        missing_10k,
        form_to_filing={
            ("10-K",): missing_10k,
            ("20-F",): valid_20f,
        },
    )
    settings = _build_settings(tmp_path=tmp_path, identity="Unit Test unit@test.local")

    client = SecClient(settings=settings, edgar_module=fake_edgar, retry_attempts=1)
    filing_ref = client.get_latest_10k("AZN")

    assert filing_ref.ticker == "AZN"
    assert filing_ref.form_type == "20-F"
    assert filing_ref.accession_number == "0000901832-25-000010"
    assert fake_edgar.get_filings_kwargs_history[:2] == [
        {"form": ["10-K"], "amendments": False},
        {"form": ["20-F"], "amendments": False},
    ]


def test_get_latest_annual_filing_returns_filing_reference(tmp_path: Path) -> None:
    """Client should normalize latest annual filing metadata into FilingRef."""

    fake_filing = _FakeFiling(
        accession_no="0000320193-24-000123",
        cik=320193,
        form="10-K",
        filing_date="2024-11-01",
        period_of_report="2024-09-28",
    )
    fake_edgar = _FakeEdgar(fake_filing)
    settings = _build_settings(tmp_path=tmp_path, identity="Unit Test unit@test.local")

    client = SecClient(settings=settings, edgar_module=fake_edgar)
    filing_ref = client.get_latest_annual_filing("aapl")

    assert fake_edgar.identity == "Unit Test unit@test.local"
    assert fake_edgar.company_calls == ["aapl"]
    assert filing_ref.ticker == "AAPL"
    assert filing_ref.cik == "0000320193"
    assert filing_ref.accession_number == "0000320193-24-000123"
    assert filing_ref.filing_date == date(2024, 11, 1)
    assert filing_ref.report_period_end == date(2024, 9, 28)


def test_get_latest_10k_parses_accepted_at_when_present(tmp_path: Path) -> None:
    """Client should parse optional SEC acceptance timestamp."""

    fake_filing = _FakeFiling(
        accession_no="0000320193-24-000123",
        cik=320193,
        form="10-K",
        filing_date="2024-11-01",
        period_of_report="2024-09-28",
        accepted_at="2024-11-01T13:45:10Z",
    )
    fake_edgar = _FakeEdgar(fake_filing)
    settings = _build_settings(tmp_path=tmp_path, identity="Unit Test unit@test.local")

    client = SecClient(settings=settings, edgar_module=fake_edgar)
    filing_ref = client.get_latest_10k("AAPL")

    assert filing_ref.accepted_at == datetime(2024, 11, 1, 13, 45, 10, tzinfo=UTC)


def test_get_latest_10k_retries_transient_get_filings_error(tmp_path: Path) -> None:
    """Client should retry transient SEC failures up to configured attempts."""

    fake_filing = _FakeFiling(
        accession_no="0000320193-24-000123",
        cik=320193,
        form="10-K",
        filing_date="2024-11-01",
        period_of_report="2024-09-28",
    )
    fake_edgar = _FakeEdgar(fake_filing)
    fake_edgar.get_filings_failures_remaining = 1
    settings = _build_settings(tmp_path=tmp_path, identity="Unit Test unit@test.local")

    client = SecClient(
        settings=settings,
        edgar_module=fake_edgar,
        retry_attempts=3,
        retry_base_delay_s=0.0,
        retry_max_delay_s=0.0,
    )
    filing_ref = client.get_latest_10k("AAPL")

    assert filing_ref.accession_number == "0000320193-24-000123"
    assert fake_edgar.get_filings_calls == 2


def test_get_latest_10k_retry_exhaustion_raises(tmp_path: Path) -> None:
    """Client should raise after retry budget is exhausted."""

    fake_filing = _FakeFiling(
        accession_no="0000320193-24-000123",
        cik=320193,
        form="10-K",
        filing_date="2024-11-01",
        period_of_report="2024-09-28",
    )
    fake_edgar = _FakeEdgar(fake_filing)
    fake_edgar.get_filings_failures_remaining = 5
    settings = _build_settings(tmp_path=tmp_path, identity="Unit Test unit@test.local")

    client = SecClient(
        settings=settings,
        edgar_module=fake_edgar,
        retry_attempts=2,
        retry_base_delay_s=0.0,
        retry_max_delay_s=0.0,
    )
    with pytest.raises(RuntimeError, match="transient get_filings failure"):
        client.get_latest_10k("AAPL")
    assert fake_edgar.get_filings_calls == 2


def test_get_latest_10k_uses_rate_limiter_for_sec_operations(tmp_path: Path) -> None:
    """Each SEC operation in get_latest_10k should acquire a limiter slot."""

    fake_filing = _FakeFiling(
        accession_no="0000320193-24-000123",
        cik=320193,
        form="10-K",
        filing_date="2024-11-01",
        period_of_report="2024-09-28",
    )
    fake_edgar = _FakeEdgar(fake_filing)
    limiter = _FakeRateLimiter()
    settings = _build_settings(tmp_path=tmp_path, identity="Unit Test unit@test.local")

    client = SecClient(
        settings=settings,
        edgar_module=fake_edgar,
        rate_limiter=limiter,
        retry_attempts=1,
    )
    client.get_latest_10k("AAPL")

    assert limiter.calls == 2


def test_sec_client_uses_host_global_limiter_by_default(tmp_path: Path) -> None:
    """Client should default to host-global limiter when none is injected."""

    fake_filing = _FakeFiling(
        accession_no="0000320193-24-000123",
        cik=320193,
        form="10-K",
        filing_date="2024-11-01",
        period_of_report="2024-09-28",
    )
    fake_edgar = _FakeEdgar(fake_filing)
    settings = _build_settings(tmp_path=tmp_path, identity="Unit Test unit@test.local")

    client = SecClient(
        settings=settings,
        edgar_module=fake_edgar,
        retry_attempts=1,
    )

    assert isinstance(client._rate_limiter, HostGlobalRateLimiter)


def test_download_filing_xbrl_normalizes_payload(tmp_path: Path) -> None:
    """Client should convert facts DataFrame rows into payload records."""

    frame = pd.DataFrame(
        [
            {
                "concept": "us-gaap:Revenues",
                "numeric_value": "391035000000",
                "value": "391035000000",
                "unit_ref": "iso4217:USD",
                "period_start": "2023-10-01",
                "period_end": "2024-09-28",
                "context_ref": "ctx_revenue",
                "decimals": -6,
            },
            {
                "concept": "us-gaap:NetIncomeLoss",
                "numeric_value": "93736000000",
                "value": "93736000000",
                "unit_ref": "iso4217:USD",
                "period_start": "2023-10-01",
                "period_end": "2024-09-28",
                "context_ref": "ctx_netincome",
                "decimals": -6,
            },
        ]
    )
    fake_filing = _FakeFiling(
        accession_no="0000320193-24-000123",
        cik=320193,
        form="10-K",
        filing_date="2024-11-01",
        period_of_report="2024-09-28",
        frame=frame,
    )
    fake_edgar = _FakeEdgar(fake_filing)
    settings = _build_settings(tmp_path=tmp_path, identity="Unit Test unit@test.local")

    client = SecClient(settings=settings, edgar_module=fake_edgar)
    filing_ref = client.get_latest_10k("AAPL")
    payload = client.download_filing_xbrl(filing_ref)

    assert payload["filing"] is not None
    assert isinstance(payload["filing"], dict)
    assert payload["filing"]["accepted_at"] is None
    facts = payload["facts"]
    assert isinstance(facts, list)
    assert len(facts) == 2
    first_fact = facts[0]
    assert isinstance(first_fact, dict)
    assert first_fact["concept"] == "us-gaap:Revenues"
    assert first_fact["unit"] == "USD"
    assert first_fact["period_end"] == "2024-09-28"
