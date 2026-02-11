"""Constituent source adapters for Phase 3 ticker-universe ingestion."""

from __future__ import annotations

import csv
import json
import logging
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol
from urllib.request import Request, urlopen

from sec_scraper.collectors.rate_limiter import HostGlobalRateLimiter
from sec_scraper.collectors.retry import retry_call
from sec_scraper.config.settings import Settings, get_settings, require_sec_identity
from sec_scraper.domain.constituents import Constituent, ConstituentProvider

logger = logging.getLogger(__name__)

_SEC_COMPANY_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"


class _RateLimiterLike(Protocol):
    """Minimal protocol used to pace SEC constituent requests."""

    def wait_for_slot(self) -> None:
        """Block until a request slot is available."""


class CuratedSubsetProvider:
    """Read a normalized ticker subset from a local CSV fixture."""

    def __init__(self, *, path: Path | None = None, settings: Settings | None = None) -> None:
        resolved_settings = settings or get_settings()
        self._path = path or resolved_settings.constituent_subset_path

    def get_constituents(self) -> list[Constituent]:
        """Return normalized constituent rows from the configured CSV path."""

        if not self._path.exists():
            raise FileNotFoundError(f"Constituent subset file not found: {self._path}")

        rows: list[Constituent] = []
        seen_tickers: set[str] = set()
        with self._path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for index, row in enumerate(reader, start=2):
                ticker = _normalize_ticker(row.get("ticker"), row_number=index)
                cik = _normalize_cik(row.get("cik"), row_number=index)
                name = _normalize_name(row.get("name"), row_number=index)
                as_of = _coerce_datetime(row.get("as_of"))
                if ticker in seen_tickers:
                    continue
                seen_tickers.add(ticker)
                rows.append(
                    Constituent(
                        ticker=ticker,
                        cik=cik,
                        name=name,
                        source="curated_subset",
                        as_of=as_of,
                    )
                )

        if not rows:
            raise ValueError(f"Constituent subset file is empty: {self._path}")
        return rows


class SecCompanyTickersProvider:
    """Load normalized constituents from SEC company_tickers JSON feed."""

    def __init__(
        self,
        *,
        settings: Settings | None = None,
        url: str = _SEC_COMPANY_TICKERS_URL,
        request_timeout_s: float = 20.0,
        rate_limiter: _RateLimiterLike | None = None,
        retry_attempts: int = 3,
        retry_base_delay_s: float = 0.2,
        retry_max_delay_s: float = 2.0,
    ) -> None:
        self._settings = settings or get_settings()
        self._url = url
        self._request_timeout_s = request_timeout_s
        if retry_attempts < 1:
            raise ValueError("retry_attempts must be >= 1")
        self._rate_limiter = rate_limiter or HostGlobalRateLimiter(
            self._settings.sec_rate_limit_rps,
            state_file=self._settings.sec_rate_limiter_state_file,
            lock_file=self._settings.sec_rate_limiter_lock_file,
        )
        self._retry_attempts = retry_attempts
        self._retry_base_delay_s = retry_base_delay_s
        self._retry_max_delay_s = retry_max_delay_s

    def get_constituents(self) -> list[Constituent]:
        """Download and normalize SEC company ticker metadata."""

        payload = self._fetch_payload()
        as_of = _coerce_datetime(payload.get("as_of"))
        rows = list(_iter_sec_entries(payload))
        constituents = [
            Constituent(
                ticker=_normalize_ticker(item.get("ticker"), row_number=index),
                cik=_normalize_cik(item.get("cik_str"), row_number=index),
                name=_normalize_name(item.get("title"), row_number=index),
                source="sec_company_tickers",
                as_of=as_of,
            )
            for index, item in enumerate(rows, start=1)
        ]
        if not constituents:
            raise ValueError("SEC company tickers feed returned no constituents.")
        return constituents

    def _fetch_payload(self) -> dict[str, object]:
        identity = require_sec_identity(self._settings)

        def _download_json_text() -> str:
            self._rate_limiter.wait_for_slot()
            request = Request(
                self._url,
                headers={
                    "User-Agent": identity,
                    "Accept": "application/json",
                },
            )
            with urlopen(request, timeout=self._request_timeout_s) as response:
                return bytes(response.read()).decode("utf-8")

        raw = self._call_sec("company_tickers_download", _download_json_text)
        loaded = json.loads(raw)
        if not isinstance(loaded, dict):
            raise ValueError("SEC company tickers response is not a JSON object.")
        return loaded

    def _call_sec(self, operation_name: str, fn: Callable[[], Any]) -> Any:
        return retry_call(
            fn,
            attempts=self._retry_attempts,
            base_delay_s=self._retry_base_delay_s,
            max_delay_s=self._retry_max_delay_s,
            logger=logger,
            operation_name=f"constituents:{operation_name}",
        )


class FallbackConstituentProvider:
    """Try primary provider first, then fallback on failure or empty result."""

    def __init__(
        self,
        *,
        primary: ConstituentProvider,
        fallback: ConstituentProvider,
    ) -> None:
        self._primary = primary
        self._fallback = fallback

    def get_constituents(self) -> list[Constituent]:
        """Return constituents from primary source or fallback source."""

        try:
            primary_rows = self._primary.get_constituents()
        except Exception as exc:
            logger.warning(
                "constituents_primary_failed error=%s provider=%s",
                exc,
                self._primary.__class__.__name__,
            )
            return self._fallback.get_constituents()

        if primary_rows:
            return primary_rows

        logger.warning(
            "constituents_primary_empty provider=%s fallback=%s",
            self._primary.__class__.__name__,
            self._fallback.__class__.__name__,
        )
        return self._fallback.get_constituents()


def _iter_sec_entries(payload: Mapping[str, object]) -> Iterable[Mapping[str, object]]:
    if "data" in payload and isinstance(payload["data"], list):
        for item in payload["data"]:
            if isinstance(item, Mapping):
                yield item
        return

    for key, value in payload.items():
        if not str(key).isdigit():
            continue
        if isinstance(value, Mapping):
            yield value


def _normalize_ticker(value: object, *, row_number: int) -> str:
    text = _coerce_text(value)
    if text is None:
        raise ValueError(f"Missing ticker value at row {row_number}.")
    return text.upper()


def _normalize_cik(value: object, *, row_number: int) -> str:
    text = _coerce_text(value)
    if text is None:
        raise ValueError(f"Missing CIK value at row {row_number}.")
    if not text.isdigit():
        raise ValueError(f"Invalid CIK value at row {row_number}: {value!r}")
    return text.zfill(10)


def _normalize_name(value: object, *, row_number: int) -> str:
    text = _coerce_text(value)
    if text is None:
        raise ValueError(f"Missing company name at row {row_number}.")
    return text


def _coerce_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _coerce_datetime(value: object) -> datetime | None:
    text = _coerce_text(value)
    if text is None:
        return None
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
