"""Structured logging configuration for application entrypoints."""

from __future__ import annotations

import logging


def configure_logging(level: str) -> None:
    """Configure root logging with a stable structured format."""

    resolved_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=resolved_level,
        format=("%(asctime)s %(levelname)s %(name)s event=%(message)s"),
    )
