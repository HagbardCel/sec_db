"""SEC filing collector client built on top of the edgar package."""

from __future__ import annotations

import importlib
import logging
from collections.abc import Callable
from datetime import date, datetime
from decimal import Decimal
from functools import partial
from typing import Any, Protocol, TypeVar

from sec_scraper.collectors.rate_limiter import HostGlobalRateLimiter
from sec_scraper.collectors.retry import retry_call
from sec_scraper.config.settings import Settings, get_settings, require_sec_identity
from sec_scraper.domain.filings import FilingRef

T = TypeVar("T")
logger = logging.getLogger(__name__)


class _RateLimiterLike(Protocol):
    """Minimal protocol used by SecClient for request pacing."""

    def wait_for_slot(self) -> None:
        """Block until a request slot is available."""


class SecClient:
    """Retrieve SEC filings and extract a raw facts payload for parsing."""

    _legacy_10k_warning_emitted = False

    def __init__(
        self,
        settings: Settings | None = None,
        edgar_module: Any | None = None,
        *,
        rate_limiter: _RateLimiterLike | None = None,
        retry_attempts: int = 3,
        retry_base_delay_s: float = 0.2,
        retry_max_delay_s: float = 2.0,
    ) -> None:
        self._settings = settings or get_settings()
        identity = require_sec_identity(self._settings)
        if retry_attempts < 1:
            raise ValueError("retry_attempts must be >= 1")

        self._edgar = edgar_module or importlib.import_module("edgar")
        self._edgar.set_identity(identity)
        self._rate_limiter = rate_limiter or HostGlobalRateLimiter(
            self._settings.sec_rate_limit_rps,
            state_file=self._settings.sec_rate_limiter_state_file,
            lock_file=self._settings.sec_rate_limiter_lock_file,
        )
        self._retry_attempts = retry_attempts
        self._retry_base_delay_s = retry_base_delay_s
        self._retry_max_delay_s = retry_max_delay_s
        self._filing_cache: dict[str, Any] = {}

    def get_latest_annual_filing(self, ticker: str) -> FilingRef:
        """Fetch latest annual filing reference for a ticker.

        The lookup prefers 10-K filings and falls back to 20-F/40-F when needed.
        """

        company = self._edgar.Company(ticker)
        ticker_upper = ticker.upper()
        last_error: RuntimeError | None = None
        for forms in (["10-K"], ["20-F"], ["40-F"]):
            filings = self._call_sec(
                "get_latest_10k:get_filings",
                partial(company.get_filings, form=forms, amendments=False),
            )
            filing_obj = self._call_sec("get_latest_10k:latest", partial(filings.latest, 1))
            accession_number = self._optional_accession_number(filing_obj)
            if accession_number is None:
                logger.info(
                    "event=annual_filing_missing_accession ticker=%s forms=%s",
                    ticker_upper,
                    forms,
                )
                continue
            try:
                filing_date = self._require_date(
                    getattr(filing_obj, "filing_date", None),
                    "filing_date",
                )
                report_period_end = self._coerce_date(getattr(filing_obj, "period_of_report", None))
                accepted_at = (
                    self._coerce_datetime(getattr(filing_obj, "accepted_at", None))
                    or self._coerce_datetime(getattr(filing_obj, "accepted", None))
                    or self._coerce_datetime(getattr(filing_obj, "acceptance_datetime", None))
                )
                filing_ref = FilingRef(
                    ticker=ticker_upper,
                    cik=self._normalize_cik(
                        getattr(filing_obj, "cik", None),
                        ticker=ticker_upper,
                        accession_number=accession_number,
                    ),
                    accession_number=accession_number,
                    form_type=str(getattr(filing_obj, "form", forms[0])),
                    filing_date=filing_date,
                    report_period_end=report_period_end,
                    accepted_at=accepted_at,
                )
            except RuntimeError as exc:
                last_error = exc
                logger.info(
                    "event=annual_filing_metadata_invalid ticker=%s forms=%s error=%s",
                    ticker_upper,
                    forms,
                    exc,
                )
                continue

            self._filing_cache[accession_number] = filing_obj
            return filing_ref

        if last_error is not None:
            raise last_error
        raise RuntimeError(
            "No annual filing with accession number found for ticker="
            f"{ticker_upper} across forms 10-K/20-F/40-F."
        )

    def get_latest_10k(self, ticker: str) -> FilingRef:
        """Backward-compatible alias for annual filing lookup.

        Deprecated: prefer `get_latest_annual_filing`.
        """

        if not SecClient._legacy_10k_warning_emitted:
            logger.info(
                "event=deprecated_api_call old_method=get_latest_10k "
                "new_method=get_latest_annual_filing"
            )
            SecClient._legacy_10k_warning_emitted = True
        return self.get_latest_annual_filing(ticker)

    def download_filing_xbrl(self, filing: FilingRef) -> dict[str, object]:
        """Download XBRL facts for a filing and return normalized raw payload."""

        filing_obj = self._resolve_filing_object(filing)
        xbrl = self._call_sec("download_filing_xbrl:xbrl", filing_obj.xbrl)
        if xbrl is None:
            raise RuntimeError(f"Filing {filing.accession_number} does not expose XBRL data.")

        facts_frame = self._call_sec(
            "download_filing_xbrl:facts_to_dataframe",
            xbrl.facts.to_dataframe,
        )
        raw_facts: list[dict[str, object]] = []
        for row in facts_frame.to_dict(orient="records"):
            concept = str(row.get("concept", "")).strip()
            numeric_value = self._to_string(row.get("numeric_value"))
            value = self._to_string(row.get("value"))
            period_end = self._coerce_date_string(row.get("period_end"))
            if not concept or period_end is None:
                continue

            raw_facts.append(
                {
                    "concept": concept,
                    "value": value or numeric_value,
                    "numeric_value": numeric_value,
                    "unit": self._normalize_unit(row.get("unit_ref")),
                    "unit_ref": self._to_string(row.get("unit_ref")) or "",
                    "period_start": self._coerce_date_string(row.get("period_start")),
                    "period_end": period_end,
                    "context_id": self._to_string(row.get("context_ref")) or "",
                    "decimals": self._to_int(row.get("decimals")),
                }
            )

        return {
            "filing": {
                "ticker": filing.ticker,
                "cik": filing.cik,
                "accession_number": filing.accession_number,
                "form_type": filing.form_type,
                "filing_date": filing.filing_date.isoformat(),
                "report_period_end": (
                    filing.report_period_end.isoformat() if filing.report_period_end else None
                ),
                "accepted_at": filing.accepted_at.isoformat() if filing.accepted_at else None,
            },
            "facts": raw_facts,
        }

    def _resolve_filing_object(self, filing: FilingRef) -> Any:
        cached = self._filing_cache.get(filing.accession_number)
        if cached is not None:
            return cached

        company = self._edgar.Company(filing.ticker)
        filings = self._call_sec(
            "resolve_filing_object:get_filings",
            lambda: company.get_filings(
                form=[filing.form_type],
                accession_number=filing.accession_number,
                amendments=True,
            ),
        )
        filing_obj = self._call_sec("resolve_filing_object:latest", lambda: filings.latest(1))
        if self._get_accession_number(filing_obj) != filing.accession_number:
            raise RuntimeError(
                f"Unable to locate filing object for accession {filing.accession_number}."
            )
        self._filing_cache[filing.accession_number] = filing_obj
        return filing_obj

    def _call_sec(self, operation_name: str, fn: Callable[[], T]) -> T:
        """Execute a SEC-bound operation with throttling and bounded retry."""

        def throttled_call() -> T:
            self._rate_limiter.wait_for_slot()
            return fn()

        return retry_call(
            throttled_call,
            attempts=self._retry_attempts,
            base_delay_s=self._retry_base_delay_s,
            max_delay_s=self._retry_max_delay_s,
            logger=logger,
            operation_name=operation_name,
        )

    @staticmethod
    def _normalize_cik(cik_value: object, *, ticker: str, accession_number: str) -> str:
        if cik_value is None:
            raise RuntimeError(
                f"SEC filing CIK missing for ticker={ticker} accession={accession_number}."
            )
        if isinstance(cik_value, int):
            if cik_value <= 0:
                raise RuntimeError(
                    f"SEC filing CIK invalid ({cik_value}) for ticker={ticker} "
                    f"accession={accession_number}."
                )
            return f"{cik_value:010d}"
        cik = str(cik_value).strip()
        if not cik or not cik.isdigit():
            raise RuntimeError(
                f"SEC filing CIK invalid ({cik_value!r}) for ticker={ticker} "
                f"accession={accession_number}."
            )
        return cik.zfill(10)

    @staticmethod
    def _optional_accession_number(filing_obj: Any) -> str | None:
        accession = getattr(filing_obj, "accession_number", None) or getattr(
            filing_obj, "accession_no", None
        )
        if accession is None:
            return None
        accession_text = str(accession).strip()
        return accession_text or None

    @staticmethod
    def _get_accession_number(filing_obj: Any) -> str:
        accession_text = SecClient._optional_accession_number(filing_obj)
        if accession_text is None:
            raise RuntimeError("SEC filing object missing accession number.")
        return accession_text

    @staticmethod
    def _require_date(value: object, field_name: str) -> date:
        parsed = SecClient._coerce_date(value)
        if parsed is None:
            raise RuntimeError(f"SEC filing {field_name} is missing or invalid.")
        return parsed

    @staticmethod
    def _coerce_date(value: object) -> date | None:
        if isinstance(value, date) and not isinstance(value, datetime):
            return value
        if isinstance(value, datetime):
            return value.date()
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        try:
            return date.fromisoformat(text[:10])
        except ValueError:
            return None

    @staticmethod
    def _coerce_date_string(value: object) -> str | None:
        parsed = SecClient._coerce_date(value)
        return parsed.isoformat() if parsed else None

    @staticmethod
    def _coerce_datetime(value: object) -> datetime | None:
        if isinstance(value, datetime):
            return value
        if value is None:
            return None
        text = str(value).strip()
        if not text:
            return None
        normalized = text.replace("Z", "+00:00")
        try:
            return datetime.fromisoformat(normalized)
        except ValueError:
            return None

    @staticmethod
    def _to_string(value: object) -> str | None:
        if value is None:
            return None
        if isinstance(value, Decimal):
            return format(value, "f")
        text = str(value).strip()
        return text or None

    @staticmethod
    def _to_int(value: object) -> int | None:
        if value is None:
            return None
        if isinstance(value, int):
            return value
        if isinstance(value, float):
            return int(value)
        text = str(value).strip()
        if not text:
            return None
        try:
            return int(text)
        except ValueError:
            return None

    @staticmethod
    def _normalize_unit(unit_ref: object) -> str:
        unit_text = SecClient._to_string(unit_ref)
        if unit_text is None:
            return ""
        normalized = unit_text.upper()
        if "USD" in normalized or "MONETARY" in normalized:
            return "USD"
        return normalized
