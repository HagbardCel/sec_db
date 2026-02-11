"""Unit tests for application settings."""

from sec_scraper.config.settings import get_settings


def test_settings_loads_defaults() -> None:
    """Settings object should load with sane defaults."""

    settings = get_settings()
    assert settings.sec_rate_limit_rps > 0
    assert settings.log_dir.name == "logs"
    assert str(settings.sample_data_dir).endswith("data/samples/sec_filings")
    assert str(settings.constituent_subset_path).endswith("resources/universe/sp500_subset.csv")
    assert settings.batch_max_tickers > 0
    assert settings.log_file_enabled is True
    assert settings.batch_failure_rate_threshold == 0.05
    assert settings.sec_rate_limiter_state_file.parent.name == ".rate_limiter"
    assert settings.sec_rate_limiter_lock_file.parent.name == ".rate_limiter"
