"""Filesystem persistence for raw SEC filing payload artifacts."""

from __future__ import annotations

import json
from pathlib import Path

from sec_scraper.config.settings import Settings, get_settings
from sec_scraper.domain.filings import FilingRef


class RawArtifactStore:
    """Persist collector payloads under deterministic filing-specific paths."""

    def __init__(self, raw_data_dir: Path | None = None, settings: Settings | None = None) -> None:
        resolved_settings = settings or get_settings()
        self._raw_data_dir = raw_data_dir or resolved_settings.raw_data_dir

    def save_filing_payload(self, filing: FilingRef, payload: dict[str, object]) -> Path:
        """Write filing payload JSON under data/raw/{cik}/{accession_number}/facts.json."""

        target_dir = self._raw_data_dir / filing.cik / filing.accession_number
        target_dir.mkdir(parents=True, exist_ok=True)
        target_path = target_dir / "facts.json"
        target_path.write_text(
            json.dumps(payload, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        return target_path
