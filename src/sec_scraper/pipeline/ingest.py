"""Phase 2 ingest orchestration for parsed metric persistence."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from sqlalchemy.orm import Session, sessionmaker

from sec_scraper.domain.filings import IngestResult, MetricFact
from sec_scraper.storage.repositories import FactRecordInput, FilingIngestRepository


@dataclass(frozen=True, slots=True)
class _PayloadFilingMetadata:
    ticker: str
    cik: str
    accession_number: str
    form_type: str
    filing_date: date
    report_period_end: date | None
    accepted_at: datetime | None
    company_name: str
    industry: str | None


def ingest_parsed_facts(
    *,
    payload: dict[str, object],
    metrics: Sequence[MetricFact],
    source_path: Path | None,
    session_factory: sessionmaker[Session],
) -> IngestResult:
    """Persist one filing + parsed metrics in a single transactional unit."""

    filing = _parse_payload_filing(payload)
    _validate_payload_facts(payload)
    fact_inputs = [
        FactRecordInput(
            metric=item.metric,
            value=item.value,
            unit=item.unit,
            period_start=item.period_start,
            period_end=item.period_end,
            context_id=item.context_id,
            fiscal_year=item.fiscal_year,
            fiscal_period=item.fiscal_period,
            decimals=item.decimals,
        )
        for item in metrics
    ]

    with session_factory() as session, session.begin():
        repository = FilingIngestRepository(session)
        repository.upsert_company(
            cik=filing.cik,
            ticker=filing.ticker,
            name=filing.company_name,
            industry=filing.industry,
        )
        filing_row = repository.upsert_filing(
            company_cik=filing.cik,
            accession_number=filing.accession_number,
            form_type=filing.form_type,
            filing_date=filing.filing_date,
            accepted_at=filing.accepted_at,
            report_period_end=filing.report_period_end,
            source_path=str(source_path) if source_path else None,
        )
        fact_count = repository.replace_facts_for_filing(
            filing_id=filing_row.id,
            company_cik=filing.cik,
            accession_number=filing.accession_number,
            facts=fact_inputs,
        )
        filing_id = filing_row.id

    return IngestResult(
        company_cik=filing.cik,
        accession_number=filing.accession_number,
        filing_id=filing_id,
        fact_count=fact_count,
    )


def _validate_payload_facts(payload: dict[str, object]) -> None:
    facts_obj = payload.get("facts")
    if not isinstance(facts_obj, list):
        raise ValueError("Payload is missing 'facts' list.")


def _parse_payload_filing(payload: dict[str, object]) -> _PayloadFilingMetadata:
    filing_obj = payload.get("filing")
    if not isinstance(filing_obj, Mapping):
        raise ValueError("Payload is missing 'filing' metadata mapping.")

    ticker = _require_text(filing_obj, "ticker")
    cik = _require_text(filing_obj, "cik")
    accession_number = _require_text(filing_obj, "accession_number")
    form_type = _require_text(filing_obj, "form_type")
    filing_date = _require_date(filing_obj.get("filing_date"), "filing_date")
    report_period_end = _coerce_date(filing_obj.get("report_period_end"))
    accepted_at = _coerce_datetime(filing_obj.get("accepted_at"))

    company_name = _coerce_text(filing_obj.get("name")) or _coerce_text(
        filing_obj.get("company_name")
    )
    resolved_name = company_name or ticker
    industry = _coerce_text(filing_obj.get("industry"))

    return _PayloadFilingMetadata(
        ticker=ticker.upper(),
        cik=cik.zfill(10),
        accession_number=accession_number,
        form_type=form_type,
        filing_date=filing_date,
        report_period_end=report_period_end,
        accepted_at=accepted_at,
        company_name=resolved_name,
        industry=industry,
    )


def _require_text(container: Mapping[str, object], key: str) -> str:
    value = _coerce_text(container.get(key))
    if value is None:
        raise ValueError(f"Payload filing metadata missing required field '{key}'.")
    return value


def _require_date(value: object, field_name: str) -> date:
    parsed = _coerce_date(value)
    if parsed is None:
        raise ValueError(f"Payload filing metadata has invalid '{field_name}'.")
    return parsed


def _coerce_text(value: object) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None


def _coerce_date(value: object) -> date | None:
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    text = _coerce_text(value)
    if text is None:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None


def _coerce_datetime(value: object) -> datetime | None:
    if isinstance(value, datetime):
        return value
    text = _coerce_text(value)
    if text is None:
        return None
    normalized = text.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None
