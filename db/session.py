"""Engine/session factory. DATABASE_URL is read from the environment so the
same code can point at PostgreSQL later without changes - only the URL
changes, everything else (models, services) stays the same.
"""
import os

from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

DEFAULT_DATABASE_URL = "sqlite:///data/churn.db"


def get_engine(database_url=None):
    database_url = database_url or os.environ.get("DATABASE_URL", DEFAULT_DATABASE_URL)
    is_sqlite = database_url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(database_url, connect_args=connect_args)

    if is_sqlite:
        # SQLite ignores foreign keys (and therefore ON DELETE CASCADE)
        # unless each connection turns it on explicitly - without this,
        # deleting a business would silently leave orphaned rows behind.
        @event.listens_for(engine, "connect")
        def _enable_sqlite_foreign_keys(dbapi_connection, _):
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

    return engine


def get_session_factory(engine=None):
    engine = engine or get_engine()
    return sessionmaker(bind=engine, expire_on_commit=False)


def get_session(engine=None) -> Session:
    """Returns a new Session. Use as a context manager:
    `with get_session() as session: ...`"""
    return get_session_factory(engine)()
