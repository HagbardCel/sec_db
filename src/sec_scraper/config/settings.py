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
    database_url: str = Field(
        default="postgresql+psycopg2://user:password@localhost:5432/sec_db"
    )
    log_level: str = Field(default="INFO")
    raw_data_dir: Path = Field(default=Path("data/raw"))

    model_config = SettingsConfigDict(
        env_file=".env",
        env_prefix="SEC_SCRAPER_",
        case_sensitive=False,
    )


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached settings to avoid repeated env parsing."""

    return Settings()
