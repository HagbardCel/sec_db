"""Unit tests for collector rate limiting."""

from __future__ import annotations

from pathlib import Path

from sec_scraper.collectors.rate_limiter import HostGlobalRateLimiter, RateLimiter


def test_wait_for_slot_first_call_does_not_sleep() -> None:
    """First request should proceed immediately without sleeping."""

    now = [100.0]
    sleeps: list[float] = []

    def clock() -> float:
        return now[0]

    def sleeper(delay: float) -> None:
        sleeps.append(delay)
        now[0] += delay

    limiter = RateLimiter(rps=5.0, clock=clock, sleeper=sleeper)
    limiter.wait_for_slot()

    assert sleeps == []


def test_wait_for_slot_immediate_second_call_sleeps_for_interval() -> None:
    """Back-to-back calls should enforce the configured interval."""

    now = [200.0]
    sleeps: list[float] = []

    def clock() -> float:
        return now[0]

    def sleeper(delay: float) -> None:
        sleeps.append(delay)
        now[0] += delay

    limiter = RateLimiter(rps=2.0, clock=clock, sleeper=sleeper)
    limiter.wait_for_slot()
    limiter.wait_for_slot()

    assert len(sleeps) == 1
    assert abs(sleeps[0] - 0.5) < 1e-9


def test_wait_for_slot_non_integer_rps_supported() -> None:
    """Limiter should handle non-integer rates correctly."""

    now = [300.0]
    sleeps: list[float] = []

    def clock() -> float:
        return now[0]

    def sleeper(delay: float) -> None:
        sleeps.append(delay)
        now[0] += delay

    limiter = RateLimiter(rps=2.5, clock=clock, sleeper=sleeper)
    limiter.wait_for_slot()
    limiter.wait_for_slot()

    assert len(sleeps) == 1
    assert abs(sleeps[0] - 0.4) < 1e-9


def test_host_global_limiter_shares_state_between_instances(tmp_path: Path) -> None:
    """Two instances sharing state should enforce aggregate interval."""

    now = [100.0]
    sleeps: list[float] = []
    state_file = tmp_path / "rl" / "state.txt"
    lock_file = tmp_path / "rl" / "lock.lock"

    def clock() -> float:
        return now[0]

    def sleeper(delay: float) -> None:
        sleeps.append(delay)
        now[0] += delay

    limiter_one = HostGlobalRateLimiter(
        rps=2.0,
        state_file=state_file,
        lock_file=lock_file,
        clock=clock,
        sleeper=sleeper,
    )
    limiter_two = HostGlobalRateLimiter(
        rps=2.0,
        state_file=state_file,
        lock_file=lock_file,
        clock=clock,
        sleeper=sleeper,
    )

    limiter_one.wait_for_slot()
    limiter_two.wait_for_slot()

    assert len(sleeps) == 1
    assert abs(sleeps[0] - 0.5) < 1e-9


def test_host_global_limiter_recovers_from_invalid_state_file(tmp_path: Path) -> None:
    """Invalid state content should be treated as no prior request timestamp."""

    now = [200.0]
    sleeps: list[float] = []
    state_file = tmp_path / "rl" / "state.txt"
    lock_file = tmp_path / "rl" / "lock.lock"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text("invalid-value", encoding="utf-8")

    def clock() -> float:
        return now[0]

    def sleeper(delay: float) -> None:
        sleeps.append(delay)
        now[0] += delay

    limiter = HostGlobalRateLimiter(
        rps=5.0,
        state_file=state_file,
        lock_file=lock_file,
        clock=clock,
        sleeper=sleeper,
    )

    limiter.wait_for_slot()

    assert sleeps == []
    parsed_state = float(state_file.read_text(encoding="utf-8"))
    assert parsed_state >= 200.0
