"""Portable SQLAlchemy column types shared by PostgreSQL and SQLite."""

from datetime import timezone

from sqlalchemy import BigInteger, DateTime, Integer, JSON
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.types import TypeDecorator


class UTCDateTime(TypeDecorator):
    """Store UTC consistently and return timezone-aware datetimes on both backends."""

    impl = DateTime
    cache_ok = True

    def load_dialect_impl(self, dialect):
        return dialect.type_descriptor(DateTime(timezone=dialect.name != "sqlite"))

    def process_bind_param(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        else:
            value = value.astimezone(timezone.utc)
        if dialect.name == "sqlite":
            return value.replace(tzinfo=None)
        return value

    def process_result_value(self, value, dialect):
        if value is None:
            return None
        if value.tzinfo is None:
            return value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc)


def primary_key_type():
    """SQLite requires INTEGER (not BIGINT) for rowid-backed autoincrement keys."""
    return BigInteger().with_variant(Integer(), "sqlite")


def json_document_type():
    """Use JSONB on PostgreSQL and SQLAlchemy's portable JSON on SQLite."""
    return JSON().with_variant(JSONB(), "postgresql")
