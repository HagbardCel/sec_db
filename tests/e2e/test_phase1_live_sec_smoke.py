"""Optional live SEC smoke test for Phase 1 collector integration."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.collectors.sec_client import SecClient
from sec_scraper.config.settings import Settings, get_settings
from sec_scraper.pipeline.tracer import run_aapl_tracer


@pytest.mark.live_sec
def test_live_sec_full_tracer_path(tmp_path: Path) -> None:
    """Run full live tracer flow when explicitly enabled."""

    if os.getenv("SEC_SCRAPER_RUN_LIVE_SEC") != "1":
        pytest.skip("Live SEC smoke test is disabled by default.")

    base_settings = get_settings()
    if not base_settings.sec_identity.strip():
        pytest.skip("SEC_SCRAPER_SEC_IDENTITY is required for live SEC smoke test.")

    settings = Settings(
        sec_identity=base_settings.sec_identity,
        sec_rate_limit_rps=base_settings.sec_rate_limit_rps,
        database_url=base_settings.database_url,
        log_level=base_settings.log_level,
        raw_data_dir=tmp_path / "raw",
        sample_data_dir=tmp_path / "samples",
        sec_rate_limiter_state_file=tmp_path / "samples" / ".rate_limiter" / "state.txt",
        sec_rate_limiter_lock_file=tmp_path / "samples" / ".rate_limiter" / "lock.lock",
    )
    client = SecClient(settings=settings)
    raw_store = RawArtifactStore(settings=settings)
    metrics = run_aapl_tracer(ticker="AAPL", sec_client=client, raw_store=raw_store)

    assert any(metric.metric == "revenue" for metric in metrics)
    assert any(metric.metric == "net_income" for metric in metrics)
    assert list((tmp_path / "raw").rglob("facts.json"))
