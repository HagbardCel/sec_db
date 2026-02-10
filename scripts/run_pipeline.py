"""Pipeline entrypoint scaffold for feasibility iterations."""

import logging

from sec_scraper.config.settings import get_settings


def main() -> None:
    """Initialize configuration and log a startup message."""

    settings = get_settings()
    logging.basicConfig(level=getattr(logging, settings.log_level.upper(), logging.INFO))
    logger = logging.getLogger(__name__)
    logger.info("Pipeline scaffold initialized. SEC rate limit=%s rps", settings.sec_rate_limit_rps)


if __name__ == "__main__":
    main()
