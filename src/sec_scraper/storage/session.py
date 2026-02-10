"""SQLAlchemy engine/session helpers for persistence workflows."""

from __future__ import annotations

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from sec_scraper.config.settings import Settings


def create_engine_from_settings(settings: Settings) -> Engine:
    """Build an engine from configured database URL."""

    return create_engine(settings.database_url)


def create_session_factory(engine: Engine) -> sessionmaker[Session]:
    """Create a session factory suitable for pipeline repository usage."""

    return sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)
