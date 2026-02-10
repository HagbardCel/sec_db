"""Unit tests for SQLAlchemy engine/session helpers."""

from __future__ import annotations

from sec_scraper.config.settings import Settings
from sec_scraper.storage.session import create_engine_from_settings, create_session_factory


def test_create_engine_and_session_factory_from_settings() -> None:
    """Session helpers should build usable SQLAlchemy objects."""

    settings = Settings(
        sec_identity="Unit Test unit@test.local",
        database_url="sqlite:///:memory:",
    )
    engine = create_engine_from_settings(settings)
    session_factory = create_session_factory(engine)

    try:
        assert engine.url.get_backend_name() == "sqlite"
        with session_factory() as session:
            assert session.bind is engine
    finally:
        engine.dispose()
