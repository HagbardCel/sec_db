"""Unit tests for run-scoped batch file logging configuration."""

from __future__ import annotations

import json
import logging
from pathlib import Path

from sec_scraper.config.logging import configure_batch_run_file_logging, configure_logging
from sec_scraper.config.settings import Settings


def test_configure_batch_run_file_logging_writes_jsonl_and_summary(tmp_path: Path) -> None:
    """Batch run logging should emit full JSONL and summary-only text logs."""

    settings = Settings(
        log_level="INFO",
        batch_log_level="INFO",
        log_dir=tmp_path / "logs",
        log_file_enabled=True,
        log_jsonl_enabled=True,
        log_summary_enabled=True,
    )
    configure_logging(settings.log_level)
    context = configure_batch_run_file_logging(
        run_id="unitrun",
        settings=settings,
    )

    logger = logging.getLogger()
    logger.info(
        "ticker_parse_completed",
        extra={
            "run_id": "unitrun",
            "event_type": "ticker_parse_completed",
            "ticker": "AAPL",
            "stage": "parse",
            "summary_event": False,
            "raw_fact_count": 12,
        },
    )
    logger.info(
        "batch_run_completed",
        extra={
            "run_id": "unitrun",
            "event_type": "batch_run_completed",
            "summary_event": True,
            "ticker_count": 1,
        },
    )
    context.close()

    assert context.jsonl_path is not None
    assert context.summary_path is not None
    assert context.jsonl_path.exists()
    assert context.summary_path.exists()

    jsonl_rows = context.jsonl_path.read_text(encoding="utf-8").strip().splitlines()
    parsed = [json.loads(row) for row in jsonl_rows]
    assert any(row.get("event_type") == "ticker_parse_completed" for row in parsed)
    assert any(row.get("event_type") == "batch_run_completed" for row in parsed)

    summary_text = context.summary_path.read_text(encoding="utf-8")
    assert "batch_run_completed" in summary_text
    assert "ticker_parse_completed" not in summary_text
