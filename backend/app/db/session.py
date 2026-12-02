import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.engine import URL, make_url
from sqlalchemy.orm import sessionmaker

PROJECT_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_POSTGRESQL_URL = "postgresql+psycopg://setad:setad@localhost:5432/setadscope"


def resolve_database_url() -> str:
    """Resolve an explicit SQLAlchemy URL or the selected local database backend."""
    configured_url = os.getenv("DATABASE_URL", "").strip()
    if configured_url:
        return configured_url

    backend = os.getenv("SETADSCOPE_DB_BACKEND", "postgresql").strip().lower()
    if backend in {"sqlite", "sqlite3"}:
        data_dir = Path(os.getenv("SETADSCOPE_DATA_DIR", str(PROJECT_ROOT / "data"))).expanduser()
        data_dir.mkdir(parents=True, exist_ok=True)
        database_path = (data_dir / "setadscope.db").resolve()
        return URL.create("sqlite", database=database_path.as_posix()).render_as_string(
            hide_password=False
        )
    if backend in {"postgres", "postgresql"}:
        return DEFAULT_POSTGRESQL_URL

    raise RuntimeError(
        "Unsupported SETADSCOPE_DB_BACKEND. Choose 'postgresql' or 'sqlite'."
    )


def create_database_engine(database_url: str):
    """Create a SQLAlchemy engine with safe defaults for the selected dialect."""
    url = make_url(database_url)
    if url.get_backend_name() == "sqlite":
        if url.database not in (None, "", ":memory:"):
            Path(url.database).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)

        sqlite_engine = create_engine(
            url,
            connect_args={"check_same_thread": False, "timeout": 30},
            pool_pre_ping=True,
        )

        @event.listens_for(sqlite_engine, "connect")
        def configure_sqlite_connection(dbapi_connection, _connection_record):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA busy_timeout=30000")
            if url.database not in (None, "", ":memory:"):
                cursor.execute("PRAGMA journal_mode=WAL")
            cursor.execute("PRAGMA synchronous=NORMAL")
            cursor.close()

        return sqlite_engine

    return create_engine(url, pool_pre_ping=True)


DATABASE_URL = resolve_database_url()
DATABASE_BACKEND = make_url(DATABASE_URL).get_backend_name()
engine = create_database_engine(DATABASE_URL)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def quarantine_sqlite_judicial_haraj(database_engine) -> None:
    """Archive confirmed legacy judicial rows without touching other notices."""
    scope = (
        "collection_group = 'executive_agencies' AND category = 'clearance' "
        "AND source = 'setad_clearance_executive_agencies'"
    )
    predicate = scope + " AND CAST(json_extract(raw_payload, '$.tagCode') AS TEXT) = '341'"
    with database_engine.begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE IF NOT EXISTS legacy_judicial_haraj AS SELECT * FROM auctions WHERE 0"
        )
        connection.exec_driver_sql(
            "INSERT INTO legacy_judicial_haraj SELECT * FROM auctions WHERE " + predicate
        )
        connection.exec_driver_sql("DELETE FROM auctions WHERE " + predicate)
        connection.exec_driver_sql(
            "UPDATE auctions SET source_url = 'https://fe.setadiran.ir/centralboard/?tagCode=343&boardCode=3' WHERE "
            + scope + " AND CAST(json_extract(raw_payload, '$.tagCode') AS TEXT) = '343'"
        )


def initialize_database() -> None:
    """Bootstrap a fresh SQLite database from ORM metadata; PostgreSQL keeps Alembic."""
    if DATABASE_BACKEND != "sqlite":
        return

    from app.db.models import Base

    Base.metadata.create_all(bind=engine)
    quarantine_sqlite_judicial_haraj(engine)


def get_db():
    with SessionLocal() as session:
        yield session
