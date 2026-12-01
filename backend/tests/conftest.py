"""Test setup.

Tests marked `db` need PostgreSQL and run against TEST_DATABASE_URL (default: database
`aiphoto_test` on the local compose Postgres). The schema is built with the real Alembic
migrations, so the migrations themselves are under test. Tables are truncated after each test.
"""

import os

import pytest

TEST_DATABASE_URL = os.environ.get(
    "TEST_DATABASE_URL", "postgresql+psycopg://aiphoto:aiphoto@localhost:5432/aiphoto_test"
)
os.environ["DATABASE_URL"] = TEST_DATABASE_URL
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
os.environ["ENV"] = "test"
os.environ["AI_USE_MOCK_PROVIDERS"] = "true"
os.environ.setdefault("ADMIN_TOKEN", "test-admin-token")
os.environ.setdefault("STARTER_CREDITS", "3")

from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.engine import make_url  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.core.db import Base, get_engine, get_session_factory  # noqa: E402

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _ensure_database() -> None:
    url = make_url(TEST_DATABASE_URL)
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(text("SELECT 1 FROM pg_database WHERE datname = :n"), {"n": url.database})
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{url.database}"'))
    admin.dispose()


@pytest.fixture(scope="session")
def migrated_db() -> None:
    _ensure_database()
    cfg = Config(os.path.join(BACKEND_DIR, "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(BACKEND_DIR, "migrations"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")


@pytest.fixture
def db(migrated_db: None):
    session: Session = get_session_factory()()
    try:
        yield session
    finally:
        session.rollback()
        session.close()
        _truncate_all()


def _truncate_all() -> None:
    tables = ", ".join(f'"{t.name}"' for t in Base.metadata.sorted_tables)
    with get_engine().begin() as conn:
        conn.execute(text(f"TRUNCATE {tables} RESTART IDENTITY CASCADE"))


@pytest.fixture(autouse=True)
def _flush_redis():
    yield
    try:
        from app.core.redis import get_redis

        get_redis().flushdb()
    except Exception:  # noqa: BLE001 - redis not needed by pure unit tests
        pass
