"""Shared fixtures for storage integration tests."""

from __future__ import annotations

import os
import uuid
from typing import cast

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, close_all_sessions, sessionmaker

from sec_scraper.config.settings import get_settings
from sec_scraper.storage import Base, create_session_factory


@pytest.fixture()
def integration_session_factory() -> sessionmaker[Session]:
    """Create a session factory for integration tests.

    Preference order:
    1. `SEC_SCRAPER_TEST_DATABASE_URL`, if set.
    2. Application `database_url` from settings.

    Phase 2 ingestion integration tests require a reachable PostgreSQL
    database and intentionally do not support SQLite fallback.
    """

    configured_url = os.getenv("SEC_SCRAPER_TEST_DATABASE_URL", get_settings().database_url)
    if not configured_url.startswith("postgresql"):
        pytest.fail(
            "Phase 2 ingestion integration tests require PostgreSQL. "
            "Set SEC_SCRAPER_TEST_DATABASE_URL to a reachable PostgreSQL URL."
        )

    session_factory, base_engine, quoted_schema_name = _build_postgres_resources(
        configured_url=configured_url
    )
    try:
        yield session_factory
    finally:
        close_all_sessions()
        with base_engine.begin() as connection:
            connection.execute(text(f"DROP SCHEMA IF EXISTS {quoted_schema_name} CASCADE"))
        base_engine.dispose()


def _build_postgres_resources(configured_url: str) -> tuple[sessionmaker[Session], Engine, str]:
    base_engine = create_engine(configured_url)
    try:
        with base_engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except OperationalError:
        base_engine.dispose()
        pytest.fail(
            "PostgreSQL test database is unreachable for Phase 2 integration tests. "
            "Set SEC_SCRAPER_TEST_DATABASE_URL to a running PostgreSQL instance."
        )

    schema_name = f"itest_{uuid.uuid4().hex[:12]}"
    quoted_schema_name = _quote_pg_identifier(schema_name)
    with base_engine.begin() as connection:
        connection.execute(text(f"CREATE SCHEMA {quoted_schema_name}"))
    schema_engine = cast(
        Engine, base_engine.execution_options(schema_translate_map={None: schema_name})
    )
    Base.metadata.create_all(schema_engine)

    session_factory = create_session_factory(schema_engine)
    return session_factory, base_engine, quoted_schema_name


def _quote_pg_identifier(identifier: str) -> str:
    escaped = identifier.replace('"', '""')
    return f'"{escaped}"'
