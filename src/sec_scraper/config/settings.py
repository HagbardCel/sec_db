"""Application settings loaded from environment variables."""

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Typed runtime configuration for the SEC scraper."""

    sec_identity: str = Field(
        default="",
        description="SEC-compliant user identity string: 'Name email@example.com'",
    )
    sec_rate_limit_rps: float = Field(default=5.0, gt=0)
    database_url: str = Field(default="postgresql+psycopg2://user:password@localhost:5432/sec_db")
    log_level: str = Field(default="INFO")
    batch_log_level: str = Field(default="")
    log_dir: Path = Field(default=Path("data/logs"))
    log_file_enabled: bool = Field(default=True)
    log_jsonl_enabled: bool = Field(default=True)
    log_summary_enabled: bool = Field(default=True)
    log_max_bytes: int = Field(default=5_000_000, ge=0)
    raw_data_dir: Path = Field(default=Path("data/raw"))
    sample_data_dir: Path = Field(default=Path("data/samples/sec_filings"))
    constituent_subset_path: Path = Field(default=Path("resources/universe/sp500_subset.csv"))
    batch_max_tickers: int = Field(default=100, gt=0)
    batch_fail_fast: bool = Field(default=False)
    batch_report_dir: Path = Field(default=Path("data/reports"))
    batch_failure_rate_threshold: float = Field(default=0.05, ge=0.0, le=1.0)
    sec_rate_limiter_state_file: Path = Field(
        default=Path("data/samples/sec_filings/.rate_limiter/last_request_at.txt")
    )
    sec_rate_limiter_lock_file: Path = Field(
        default=Path("data/samples/sec_filings/.rate_limiter/lockfile.lock")
    )

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="SEC_SCRAPER_",
        case_sensitive=False,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings to avoid repeated env parsing."""

    return Settings()


def require_sec_identity(settings: Settings) -> str:
    """Return SEC identity string or raise if it is not configured."""

    identity = settings.sec_identity.strip()
    if not identity:
        raise ValueError(
            "SEC_SCRAPER_SEC_IDENTITY must be set to a valid SEC-compliant identity string."
        )
    return identity
