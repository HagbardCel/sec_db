"""Run live Phase 3 acceptance evidence batch against representative subset."""

from __future__ import annotations

import argparse
import subprocess
import sys
from pathlib import Path

from sec_scraper.collectors import CuratedSubsetProvider
from sec_scraper.config.settings import get_settings


def _curated_constituent_count() -> int:
    settings = get_settings()
    return len(CuratedSubsetProvider(settings=settings).get_constituents())


def _validate_acceptance_inputs(args: argparse.Namespace) -> None:
    if args.max_acceptance_tickers < args.min_acceptance_tickers:
        raise SystemExit("--max-acceptance-tickers must be >= --min-acceptance-tickers.")

    if args.limit < args.min_acceptance_tickers:
        raise SystemExit(
            f"--limit ({args.limit}) must be >= --min-acceptance-tickers "
            f"({args.min_acceptance_tickers}) for acceptance runs."
        )
    if not 0.0 <= args.min_revenue_hit_rate <= 1.0:
        raise SystemExit("--min-revenue-hit-rate must be between 0.0 and 1.0.")
    if not 0.0 <= args.min_net_income_hit_rate <= 1.0:
        raise SystemExit("--min-net-income-hit-rate must be between 0.0 and 1.0.")

    if args.provider in {"curated", "fallback"}:
        curated_count = _curated_constituent_count()
        if curated_count < args.min_acceptance_tickers:
            if args.provider == "fallback":
                raise SystemExit(
                    "Fallback provider currently returns primary curated rows when non-empty. "
                    f"Curated universe has {curated_count} tickers, below required minimum "
                    f"{args.min_acceptance_tickers}. Use --provider sec for live acceptance runs."
                )
            raise SystemExit(
                f"Curated provider has {curated_count} tickers, below required minimum "
                f"{args.min_acceptance_tickers} for acceptance runs."
            )


def main() -> None:
    """Execute live Phase 3 batch run with acceptance checks enabled."""

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--provider", choices=["curated", "sec", "fallback"], default="sec")
    parser.add_argument("--report-path", type=Path, default=None)
    parser.add_argument("--schema-path", type=Path, default=None)
    parser.add_argument("--log-dir", type=Path, default=None)
    parser.add_argument("--max-failure-rate", type=float, default=None)
    parser.add_argument("--min-acceptance-tickers", type=int, default=50)
    parser.add_argument("--max-acceptance-tickers", type=int, default=100)
    parser.add_argument("--min-revenue-hit-rate", type=float, default=0.8)
    parser.add_argument("--min-net-income-hit-rate", type=float, default=0.75)
    parser.add_argument("--skip-policy", choices=["strict"], default="strict")
    args = parser.parse_args()
    _validate_acceptance_inputs(args)

    cmd = [
        sys.executable,
        "scripts/run_batch_ingest.py",
        "--provider",
        args.provider,
        "--limit",
        str(args.limit),
        "--acceptance-check",
        "--min-acceptance-tickers",
        str(args.min_acceptance_tickers),
        "--max-acceptance-tickers",
        str(args.max_acceptance_tickers),
        "--min-revenue-hit-rate",
        str(args.min_revenue_hit_rate),
        "--min-net-income-hit-rate",
        str(args.min_net_income_hit_rate),
        "--skip-policy",
        args.skip_policy,
    ]
    if args.report_path is not None:
        cmd.extend(["--report-path", str(args.report_path)])
    if args.schema_path is not None:
        cmd.extend(["--schema-path", str(args.schema_path)])
    if args.log_dir is not None:
        cmd.extend(["--log-dir", str(args.log_dir)])
    if args.max_failure_rate is not None:
        cmd.extend(["--max-failure-rate", str(args.max_failure_rate)])

    raise SystemExit(subprocess.call(cmd))


if __name__ == "__main__":
    main()
