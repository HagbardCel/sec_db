"""Unit tests for Phase 3 live acceptance wrapper script."""

from __future__ import annotations

import pytest

import scripts.run_phase3_acceptance_live as run_phase3_acceptance_live


def test_main_builds_sec_acceptance_command_by_default(monkeypatch: pytest.MonkeyPatch) -> None:
    """Default invocation should run acceptance check with SEC provider."""

    captured: dict[str, object] = {}

    def _fake_call(cmd: list[str]) -> int:
        captured["cmd"] = cmd
        return 0

    monkeypatch.setattr(run_phase3_acceptance_live.subprocess, "call", _fake_call)
    monkeypatch.setattr(
        run_phase3_acceptance_live.sys,
        "argv",
        ["run_phase3_acceptance_live.py", "--limit", "50"],
    )

    with pytest.raises(SystemExit) as exc_info:
        run_phase3_acceptance_live.main()

    assert exc_info.value.code == 0
    assert captured["cmd"] == [
        run_phase3_acceptance_live.sys.executable,
        "scripts/run_batch_ingest.py",
        "--provider",
        "sec",
        "--limit",
        "50",
        "--acceptance-check",
        "--min-acceptance-tickers",
        "50",
        "--max-acceptance-tickers",
        "100",
        "--min-revenue-hit-rate",
        "0.8",
        "--min-net-income-hit-rate",
        "0.75",
        "--skip-policy",
        "strict",
    ]


def test_main_rejects_fallback_when_curated_universe_below_minimum(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fallback acceptance should fail fast when curated source is too small."""

    monkeypatch.setattr(run_phase3_acceptance_live, "_curated_constituent_count", lambda: 20)
    monkeypatch.setattr(
        run_phase3_acceptance_live.sys,
        "argv",
        [
            "run_phase3_acceptance_live.py",
            "--provider",
            "fallback",
            "--limit",
            "50",
        ],
    )

    with pytest.raises(SystemExit, match="Use --provider sec"):
        run_phase3_acceptance_live.main()


def test_main_rejects_limit_below_acceptance_minimum(monkeypatch: pytest.MonkeyPatch) -> None:
    """Acceptance run should fail fast when limit is below minimum ticker gate."""

    monkeypatch.setattr(
        run_phase3_acceptance_live.sys,
        "argv",
        [
            "run_phase3_acceptance_live.py",
            "--provider",
            "sec",
            "--limit",
            "20",
            "--min-acceptance-tickers",
            "50",
        ],
    )

    with pytest.raises(SystemExit, match="must be >= --min-acceptance-tickers"):
        run_phase3_acceptance_live.main()
