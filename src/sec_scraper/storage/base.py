"""Shared SQLAlchemy base and metadata configuration.

This module centralizes metadata naming conventions so generated constraints and
indexes are deterministic across environments and migrations.
"""

from sqlalchemy import MetaData
from sqlalchemy.orm import DeclarativeBase

# Stable naming keeps Alembic diffs readable and avoids backend-generated names.
NAMING_CONVENTION: dict[str, str] = {
    "ix": "ix_%(table_name)s_%(column_0_name)s",
    "uq": "uq_%(table_name)s_%(column_0_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    """Declarative base shared by all persistence models."""

    metadata = MetaData(naming_convention=NAMING_CONVENTION)

