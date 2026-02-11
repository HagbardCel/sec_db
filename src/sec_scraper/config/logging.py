"""Structured logging configuration for application entrypoints."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

from sec_scraper.config.settings import Settings

_LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s event=%(message)s"
_RESERVED_LOG_RECORD_ATTRS = set(logging.makeLogRecord({}).__dict__.keys())


def configure_logging(level: str) -> None:
    """Configure root logging with a stable structured console format."""

    resolved_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=resolved_level,
        format=_LOG_FORMAT,
        force=True,
    )


@dataclass(slots=True)
class BatchRunLogContext:
    """Tracking object for run-scoped file handlers."""

    run_id: str
    jsonl_path: Path | None
    summary_path: Path | None
    handlers: tuple[logging.Handler, ...]

    def close(self) -> None:
        """Detach and close all handlers created for this batch run."""

        root_logger = logging.getLogger()
        for handler in self.handlers:
            root_logger.removeHandler(handler)
            handler.close()


class _SummaryEventFilter(logging.Filter):
    """Allow only high-level summary events into summary log files."""

    def filter(self, record: logging.LogRecord) -> bool:
        return bool(getattr(record, "summary_event", False))


class _JsonLinesFormatter(logging.Formatter):
    """Emit log records as one JSON object per line."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": self.formatTime(record, self.datefmt),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extras = {
            key: value
            for key, value in record.__dict__.items()
            if key not in _RESERVED_LOG_RECORD_ATTRS and not key.startswith("_")
        }
        payload.update(extras)
        if record.exc_info:
            payload["exc_info"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_batch_run_file_logging(
    *,
    run_id: str,
    settings: Settings,
    report_dir: Path | None = None,
) -> BatchRunLogContext:
    """Attach run-scoped file handlers for batch workflows."""

    if not settings.log_file_enabled:
        return BatchRunLogContext(run_id=run_id, jsonl_path=None, summary_path=None, handlers=())

    log_dir = report_dir or settings.log_dir
    log_dir.mkdir(parents=True, exist_ok=True)
    resolved_level = settings.batch_log_level.strip() or settings.log_level
    level = getattr(logging, resolved_level.upper(), logging.INFO)
    max_bytes = settings.log_max_bytes

    handlers: list[logging.Handler] = []
    jsonl_path: Path | None = None
    summary_path: Path | None = None

    if settings.log_jsonl_enabled:
        jsonl_path = log_dir / f"batch_{run_id}.jsonl"
        jsonl_handler = _build_file_handler(path=jsonl_path, level=level, max_bytes=max_bytes)
        jsonl_handler.setFormatter(_JsonLinesFormatter())
        handlers.append(jsonl_handler)

    if settings.log_summary_enabled:
        summary_path = log_dir / f"batch_{run_id}.summary.log"
        summary_handler = _build_file_handler(path=summary_path, level=level, max_bytes=max_bytes)
        summary_handler.addFilter(_SummaryEventFilter())
        summary_handler.setFormatter(logging.Formatter(_LOG_FORMAT))
        handlers.append(summary_handler)

    root_logger = logging.getLogger()
    for handler in handlers:
        root_logger.addHandler(handler)

    return BatchRunLogContext(
        run_id=run_id,
        jsonl_path=jsonl_path,
        summary_path=summary_path,
        handlers=tuple(handlers),
    )


def _build_file_handler(*, path: Path, level: int, max_bytes: int) -> logging.Handler:
    handler: logging.Handler
    if max_bytes > 0:
        handler = RotatingFileHandler(
            path,
            encoding="utf-8",
            maxBytes=max_bytes,
            backupCount=3,
        )
    else:
        handler = logging.FileHandler(path, encoding="utf-8")
    handler.setLevel(level)
    return handler
