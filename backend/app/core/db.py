"""Database engine and session handling (SQLite by default, PostgreSQL via DATABASE_URL)."""
from collections.abc import Generator

from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from .config import get_settings

settings = get_settings()
is_sqlite = settings.database_url.startswith("sqlite")
engine = create_engine(
    settings.database_url,
    connect_args={"check_same_thread": False} if is_sqlite else {},
    pool_pre_ping=True,
)

if is_sqlite:
    @event.listens_for(engine, "connect")
    def _sqlite_pragmas(dbapi_conn, _):  # pragma: no cover - driver hook
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from .. import models  # noqa: F401  (register models)

    Base.metadata.create_all(engine)
    _add_missing_columns()
    if is_sqlite:
        with engine.begin() as conn:
            conn.execute(text(
                "CREATE VIRTUAL TABLE IF NOT EXISTS doc_fts USING fts5("
                "doc_id UNINDEXED, shipment_id UNINDEXED, filename, doc_type, buyer, seller, hs_codes, content)"
            ))


def _add_missing_columns() -> None:
    """Lightweight forward migration: add columns introduced after a database was created."""
    from sqlalchemy import inspect

    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.sorted_tables:
            if not insp.has_table(table.name):
                continue
            have = {c["name"] for c in insp.get_columns(table.name)}
            for col in table.columns:
                if col.name not in have:
                    ddl = col.type.compile(dialect=engine.dialect)
                    default = "'{}'" if ddl.upper() in {"JSON", "JSONB"} else "''" if "CHAR" in ddl.upper() or "TEXT" in ddl.upper() else "0"
                    conn.execute(text(f'ALTER TABLE {table.name} ADD COLUMN {col.name} {ddl} DEFAULT {default}'))
