"""Unit tests for application settings."""

from sec_scraper.config.settings import get_settings


def test_settings_loads_defaults() -> None:
    """Settings object should load with sane defaults."""

    settings = get_settings()
    assert settings.sec_rate_limit_rps > 0
    assert str(settings.sample_data_dir).endswith("data/samples/sec_filings")
    assert settings.sec_rate_limiter_state_file.parent.name == ".rate_limiter"
    assert settings.sec_rate_limiter_lock_file.parent.name == ".rate_limiter"
