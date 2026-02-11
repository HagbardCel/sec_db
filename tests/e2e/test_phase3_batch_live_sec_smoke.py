"""Optional live SEC smoke test for Phase 3 batch ingestion flow."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from sqlalchemy.orm import close_all_sessions

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.collectors.sec_client import SecClient
from sec_scraper.config.settings import Settings, get_settings
from sec_scraper.domain.batch import TickerBatchResult
from sec_scraper.domain.constituents import Constituent
from sec_scraper.pipeline.batch_ingest import run_batch_ingest
from sec_scraper.storage import Base, create_engine_from_settings, create_session_factory


class _LiveSmokeConstituentProvider:
    """Small fixed universe for optional live Phase 3 smoke validation."""

    def get_constituents(self) -> list[Constituent]:
        return [
            Constituent("AAPL", "0000320193", "Apple Inc.", source="live_smoke"),
            Constituent("MSFT", "0000789019", "Microsoft Corporation", source="live_smoke"),
            Constituent("NVDA", "0001045810", "NVIDIA Corporation", source="live_smoke"),
        ]


@pytest.mark.live_sec
def test_phase3_live_batch_ingest_smoke(tmp_path: Path) -> None:
    """Run optional live Phase 3 smoke path for three representative tickers."""

    if os.getenv("SEC_SCRAPER_RUN_LIVE_SEC") != "1":
        pytest.skip("Live SEC smoke test is disabled by default.")

    base_settings = get_settings()
    if not base_settings.sec_identity.strip():
        pytest.skip("SEC_SCRAPER_SEC_IDENTITY is required for live SEC smoke test.")

    settings = Settings(
        sec_identity=base_settings.sec_identity,
        sec_rate_limit_rps=base_settings.sec_rate_limit_rps,
        database_url=f"sqlite:///{tmp_path / 'phase3_live_smoke.sqlite'}",
        log_level=base_settings.log_level,
        raw_data_dir=tmp_path / "raw",
        sample_data_dir=tmp_path / "samples",
        batch_report_dir=tmp_path / "reports",
        sec_rate_limiter_state_file=tmp_path / "samples" / ".rate_limiter" / "state.txt",
        sec_rate_limiter_lock_file=tmp_path / "samples" / ".rate_limiter" / "lock.lock",
    )

    collector = SecClient(settings=settings)
    raw_store = RawArtifactStore(settings=settings)
    engine = create_engine_from_settings(settings)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    try:
        summary = run_batch_ingest(
            constituent_provider=_LiveSmokeConstituentProvider(),
            collector=collector,
            raw_store=raw_store,
            session_factory=session_factory,
            max_tickers=3,
            fail_fast=False,
            run_id="phase3_live_smoke",
            provider_mode="live_smoke",
        )
    finally:
        close_all_sessions()
        engine.dispose()

    assert summary.ticker_count == 3
    successful_rows = [row for row in summary.results if row.status == "success"]
    if not successful_rows and all(_is_network_resolution_failure(row) for row in summary.results):
        pytest.skip("Skipping live SEC smoke due to transient network unreachability.")
    assert summary.success_count >= 1
    assert summary.failure_rate <= 1.0
    assert successful_rows
    for row in successful_rows:
        assert row.source_path is not None
        assert Path(row.source_path).exists()


def _is_network_resolution_failure(row: TickerBatchResult) -> bool:
    if row.error_code not in {"filing_lookup_error", "download_error"}:
        return False
    message = (row.error_message or "").lower()
    return (
        "temporary failure in name resolution" in message
        or "nodename nor servname provided" in message
        or "name or service not known" in message
    )
