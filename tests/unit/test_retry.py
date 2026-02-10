"""Unit tests for collector retry helper."""

from __future__ import annotations

import pytest

from sec_scraper.collectors.retry import retry_call


def test_retry_call_returns_immediately_on_success() -> None:
    """Successful call should not sleep or retry."""

    sleeps: list[float] = []

    def fn() -> str:
        return "ok"

    result = retry_call(
        fn,
        attempts=3,
        base_delay_s=0.1,
        max_delay_s=1.0,
        sleeper=lambda delay: sleeps.append(delay),
    )

    assert result == "ok"
    assert sleeps == []


def test_retry_call_retries_then_succeeds() -> None:
    """Transient failure should retry and then return result."""

    sleeps: list[float] = []
    attempts = {"count": 0}

    def fn() -> str:
        attempts["count"] += 1
        if attempts["count"] == 1:
            raise RuntimeError("temporary error")
        return "ok"

    result = retry_call(
        fn,
        attempts=3,
        base_delay_s=0.1,
        max_delay_s=1.0,
        sleeper=lambda delay: sleeps.append(delay),
    )

    assert result == "ok"
    assert attempts["count"] == 2
    assert sleeps == [0.1]


def test_retry_call_raises_after_exhaustion() -> None:
    """Retry helper should raise final exception when attempts are exhausted."""

    sleeps: list[float] = []
    attempts = {"count": 0}

    def fn() -> str:
        attempts["count"] += 1
        raise RuntimeError("always fails")

    with pytest.raises(RuntimeError, match="always fails"):
        retry_call(
            fn,
            attempts=3,
            base_delay_s=0.1,
            max_delay_s=1.0,
            sleeper=lambda delay: sleeps.append(delay),
        )

    assert attempts["count"] == 3
    assert sleeps == [0.1, 0.2]
