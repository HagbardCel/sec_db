"""Optional live SEC smoke test for end-to-end ingestion path."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from sec_scraper.collectors.raw_store import RawArtifactStore
from sec_scraper.collectors.sec_client import SecClient
from sec_scraper.config.settings import Settings, get_settings
from sec_scraper.parsers.metric_parser import (
    parse_canonical_metrics,
    validate_metrics_against_payload,
)
from sec_scraper.pipeline.ingest import ingest_parsed_facts
from sec_scraper.storage import Base, create_engine_from_settings, create_session_factory
from sec_scraper.storage.repositories import MetricQueryRepository


@pytest.mark.live_sec
def test_live_sec_fetch_parse_ingest_query_e2e(tmp_path: Path) -> None:
    """Run full live ingestion path when explicitly enabled."""

    if os.getenv("SEC_SCRAPER_RUN_LIVE_SEC") != "1":
        pytest.skip("Live SEC smoke test is disabled by default.")

    base_settings = get_settings()
    if not base_settings.sec_identity.strip():
        pytest.skip("SEC_SCRAPER_SEC_IDENTITY is required for live SEC smoke test.")

    settings = Settings(
        sec_identity=base_settings.sec_identity,
        sec_rate_limit_rps=base_settings.sec_rate_limit_rps,
        database_url=f"sqlite:///{tmp_path / 'phase2_live_e2e.sqlite'}",
        log_level=base_settings.log_level,
        raw_data_dir=tmp_path / "raw",
        sample_data_dir=tmp_path / "samples",
        sec_rate_limiter_state_file=tmp_path / "samples" / ".rate_limiter" / "state.txt",
        sec_rate_limiter_lock_file=tmp_path / "samples" / ".rate_limiter" / "lock.lock",
    )

    client = SecClient(settings=settings)
    raw_store = RawArtifactStore(settings=settings)

    filing = client.get_latest_10k("AAPL")
    payload = client.download_filing_xbrl(filing=filing)
    source_path = raw_store.save_filing_payload(filing=filing, payload=payload)

    metrics = parse_canonical_metrics(payload=payload)
    validate_metrics_against_payload(metrics=metrics, payload=payload)

    engine = create_engine_from_settings(settings)
    Base.metadata.create_all(engine)
    session_factory = create_session_factory(engine)

    try:
        result = ingest_parsed_facts(
            payload=payload,
            metrics=metrics,
            source_path=source_path,
            session_factory=session_factory,
        )
        with session_factory() as session:
            rows = MetricQueryRepository(session).get_latest_metrics_for_periods(
                company_cik=result.company_cik
            )
    finally:
        engine.dispose()

    assert source_path.exists()
    assert result.fact_count >= 2
    metric_names = {row.metric for row in rows}
    assert "revenue" in metric_names
    assert "net_income" in metric_names
