"""Simple rate limiting utility for outbound SEC requests."""

from __future__ import annotations

import fcntl
import threading
import time
from collections.abc import Callable
from pathlib import Path


class RateLimiter:
    """Enforce a maximum requests-per-second cadence across calls."""

    def __init__(
        self,
        rps: float,
        clock: Callable[[], float] | None = None,
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        if rps <= 0:
            raise ValueError("rps must be greater than zero")
        self._min_interval = 1.0 / rps
        self._clock = clock or time.monotonic
        self._sleeper = sleeper or time.sleep
        self._next_allowed_at = 0.0
        self._lock = threading.Lock()

    def wait_for_slot(self) -> None:
        """Block until the next request slot is available."""

        with self._lock:
            now = self._clock()
            delay = self._next_allowed_at - now
            if delay > 0:
                self._sleeper(delay)
                now = self._clock()
            self._next_allowed_at = now + self._min_interval


class HostGlobalRateLimiter:
    """Enforce request cadence across processes using filesystem lock/state."""

    def __init__(
        self,
        rps: float,
        *,
        state_file: Path,
        lock_file: Path,
        clock: Callable[[], float] | None = None,
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        if rps <= 0:
            raise ValueError("rps must be greater than zero")
        self._min_interval = 1.0 / rps
        self._state_file = state_file
        self._lock_file = lock_file
        self._clock = clock or time.time
        self._sleeper = sleeper or time.sleep
        self._state_file.parent.mkdir(parents=True, exist_ok=True)
        self._lock_file.parent.mkdir(parents=True, exist_ok=True)

    def wait_for_slot(self) -> None:
        """Block until the next host-global request slot is available."""

        with self._lock_file.open("a+", encoding="utf-8") as lock_handle:
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_EX)
            last_request_at = self._read_last_request_timestamp()
            now = self._clock()
            delay = (last_request_at + self._min_interval) - now
            if delay > 0:
                self._sleeper(delay)
                now = self._clock()
            self._write_last_request_timestamp(now)
            fcntl.flock(lock_handle.fileno(), fcntl.LOCK_UN)

    def _read_last_request_timestamp(self) -> float:
        if not self._state_file.exists():
            return 0.0
        raw_text = self._state_file.read_text(encoding="utf-8").strip()
        if not raw_text:
            return 0.0
        try:
            return float(raw_text)
        except ValueError:
            return 0.0

    def _write_last_request_timestamp(self, value: float) -> None:
        self._state_file.write_text(f"{value:.12f}", encoding="utf-8")
