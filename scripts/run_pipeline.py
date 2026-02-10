"""Pipeline entrypoint for the Phase 1 tracer workflow."""

import logging

from sec_scraper.config.logging import configure_logging
from sec_scraper.config.settings import get_settings
from sec_scraper.pipeline.tracer import run_aapl_tracer


def main() -> None:
    """Execute the Phase 1 tracer pipeline."""

    settings = get_settings()
    configure_logging(level=settings.log_level)
    logger = logging.getLogger(__name__)
    metrics = run_aapl_tracer()
    logger.info(
        "Tracer completed metric_count=%s sec_rate_limit_rps=%s",
        len(metrics),
        settings.sec_rate_limit_rps,
    )


if __name__ == "__main__":
    main()
