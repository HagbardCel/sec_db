"""Capture one live SEC filing payload and export deterministic regression fixture."""

from __future__ import annotations

import argparse
import hashlib
import json
import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.collectors.sec_client import SecClient
from sec_scraper.config.logging import configure_logging
from sec_scraper.config.settings import Settings, get_settings
from sec_scraper.domain.filings import FilingRef

logger = logging.getLogger(__name__)


def capture_live_filing(
    ticker: str,
    *,
    capture_dir: Path | None = None,
    settings: Settings | None = None,
) -> tuple[FilingRef, dict[str, object], Path]:
    """Capture latest annual filing payload for ticker into local sample-data storage."""

    resolved_settings = settings or get_settings()
    client = SecClient(settings=resolved_settings)
    store = RawArtifactStore(
        raw_data_dir=capture_dir or resolved_settings.sample_data_dir,
        settings=resolved_settings,
    )

    filing = client.get_latest_annual_filing(ticker=ticker)
    payload = client.download_filing_xbrl(filing=filing)
    payload_path = store.save_filing_payload(filing=filing, payload=payload)

    metadata_path = payload_path.parent / "metadata.json"
    metadata = {
        "ticker": filing.ticker,
        "cik": filing.cik,
        "accession_number": filing.accession_number,
        "form_type": filing.form_type,
        "filing_date": filing.filing_date.isoformat(),
        "report_period_end": (
            filing.report_period_end.isoformat() if filing.report_period_end is not None else None
        ),
        "captured_at_utc": datetime.now(UTC).isoformat(),
        "source": "live_sec_capture",
    }
    metadata_path.write_text(json.dumps(metadata, indent=2, sort_keys=True), encoding="utf-8")

    return filing, payload, payload_path


def export_regression_fixture(
    payload: dict[str, object],
    output_path: Path,
    *,
    max_facts: int | None = None,
) -> Path:
    """Export payload as deterministic fixture JSON for offline regression tests."""

    facts_obj = payload.get("facts")
    if not isinstance(facts_obj, list):
        raise ValueError("Payload must include a list under 'facts'.")

    filing_obj = payload.get("filing")
    if not isinstance(filing_obj, dict):
        raise ValueError("Payload must include a filing dictionary under 'filing'.")

    facts: list[dict[str, Any]] = []
    for item in facts_obj:
        if isinstance(item, dict):
            facts.append(item)

    sorted_facts = sorted(
        facts,
        key=lambda fact: (
            str(fact.get("concept", "")),
            str(fact.get("period_end", "")),
            str(fact.get("context_id", "")),
            str(fact.get("numeric_value", "")),
        ),
    )
    if max_facts is not None:
        sorted_facts = sorted_facts[:max_facts]

    normalized = {"filing": dict(filing_obj), "facts": sorted_facts}
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(normalized, indent=2, sort_keys=True), encoding="utf-8")
    return output_path


def build_snapshot_manifest(
    *,
    filing: FilingRef,
    payload: dict[str, object],
    fixture_path: Path,
) -> dict[str, object]:
    """Build manifest metadata for a committed offline regression fixture."""

    fixture_bytes = fixture_path.read_bytes()
    digest = hashlib.sha256(fixture_bytes).hexdigest()
    facts_obj = payload.get("facts")
    facts_count = len(facts_obj) if isinstance(facts_obj, list) else 0
    return {
        "ticker": filing.ticker,
        "accession_number": filing.accession_number,
        "report_period_end": (
            filing.report_period_end.isoformat() if filing.report_period_end is not None else None
        ),
        "captured_at_utc": datetime.now(UTC).isoformat(),
        "facts_count": facts_count,
        "sha256": digest,
        "required_metrics": ["revenue", "net_income"],
    }


def write_snapshot_manifest(manifest: dict[str, object], output_path: Path) -> Path:
    """Persist fixture manifest in deterministic JSON format."""

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(manifest, indent=2, sort_keys=True), encoding="utf-8")
    return output_path


def main() -> None:
    """Capture live filing and export deterministic offline regression fixture."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ticker", default="AAPL")
    parser.add_argument("--capture-dir", type=Path, default=None)
    parser.add_argument(
        "--fixture-out",
        type=Path,
        default=Path("tests/fixtures/aapl_latest_10k_live_snapshot.json"),
    )
    parser.add_argument("--manifest-out", type=Path, default=None)
    parser.add_argument("--max-facts", type=int, default=None)
    args = parser.parse_args()

    settings = get_settings()
    configure_logging(settings.log_level)

    filing, payload, payload_path = capture_live_filing(
        ticker=args.ticker,
        capture_dir=args.capture_dir,
        settings=settings,
    )
    fixture_path = export_regression_fixture(
        payload=payload,
        output_path=args.fixture_out,
        max_facts=args.max_facts,
    )
    manifest_path = args.manifest_out or args.fixture_out.with_suffix(".manifest.json")
    manifest = build_snapshot_manifest(
        filing=filing,
        payload=payload,
        fixture_path=fixture_path,
    )
    write_snapshot_manifest(manifest=manifest, output_path=manifest_path)

    logger.info(
        "Captured filing ticker=%s accession=%s payload_path=%s fixture_path=%s "
        "manifest_path=%s fact_count=%s",
        filing.ticker,
        filing.accession_number,
        payload_path,
        fixture_path,
        manifest_path,
        len(payload.get("facts", [])) if isinstance(payload.get("facts"), list) else 0,
    )


if __name__ == "__main__":
    main()
