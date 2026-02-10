"""Retry helper for transient collector operations."""

from __future__ import annotations

import logging
import time
from collections.abc import Callable


def retry_call[T](
    fn: Callable[[], T],
    *,
    attempts: int = 3,
    base_delay_s: float = 0.2,
    max_delay_s: float = 2.0,
    retry_on: tuple[type[Exception], ...] = (Exception,),
    sleeper: Callable[[float], None] | None = None,
    logger: logging.Logger | None = None,
    operation_name: str = "collector_call",
) -> T:
    """Execute callable with bounded exponential-backoff retry."""

    if attempts < 1:
        raise ValueError("attempts must be >= 1")
    if base_delay_s < 0 or max_delay_s < 0:
        raise ValueError("delay values must be >= 0")

    sleep_func = sleeper or time.sleep
    log = logger or logging.getLogger(__name__)

    for attempt_index in range(attempts):
        try:
            return fn()
        except retry_on:
            if attempt_index == attempts - 1:
                raise
            delay = min(base_delay_s * (2**attempt_index), max_delay_s)
            log.warning(
                "Retrying SEC operation=%s attempt=%s/%s delay_s=%.3f",
                operation_name,
                attempt_index + 1,
                attempts,
                delay,
            )
            sleep_func(delay)

    raise RuntimeError("retry_call reached unreachable state")
