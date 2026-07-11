"""Engine/session factory. DATABASE_URL is read from the environment (via a
backend/.env file if present - see .env.example) so the same code can point
at a different Postgres instance, or briefly at SQLite for a test, without
changing anything else (models, services stay the same).
"""
import os

from dotenv import load_dotenv
from sqlalchemy import create_engine, event
from sqlalchemy.orm import Session, sessionmaker

load_dotenv()

# Stage B's real default is the docker-compose Postgres - SQLite is now only
# used for tests (an explicit temp-file URL) and the frozen streamlit_demo
# (its own self-contained SQLite file, passed explicitly - see its ui_common.py).
DEFAULT_DATABASE_URL = "postgresql+psycopg2://churn:churn_dev_password@localhost:5432/churn"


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
