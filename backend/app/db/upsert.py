"""Small dialect adapter for the two supported SQLAlchemy databases."""

from sqlalchemy.dialects.postgresql import insert as postgresql_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert


def insert_for_session(session, model):
    """Return an INSERT statement with ON CONFLICT support for the active backend."""
    dialect = session.get_bind().dialect.name
    if dialect == "postgresql":
        return postgresql_insert(model)
    if dialect == "sqlite":
        return sqlite_insert(model)
    raise RuntimeError(f"Unsupported database dialect for SetadScope upserts: {dialect}")
