import os

os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://reel:reel@localhost:5433/reel_test")
os.environ.setdefault("APP_TOKEN", "test-token")
os.environ.setdefault("SESSION_SECRET", "test-secret")
os.environ.setdefault("COOKIE_SECURE", "false")
os.environ.setdefault("REEL_WARMUP", "0")
# Never pick up a developer's own backend/scrollback.yaml: tests start from the built-in defaults.
os.environ.setdefault("SCROLLBACK_CONFIG", os.path.join(os.path.dirname(__file__), "fixtures", "no-such-scrollback.yaml"))
# Tests use a bag-of-words fake embedder whose distances are larger than e5's; production defaults are e5-calibrated.
os.environ.setdefault("RELATED_MAX_DISTANCE", "0.75")
os.environ.setdefault("CONNECT_MAX_DISTANCE", "0.6")

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session


def _ensure_database(url: str) -> None:
    base, name = url.rsplit("/", 1)
    admin = create_engine(base + "/reel", isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        if not c.execute(text("SELECT 1 FROM pg_database WHERE datname=:n"), {"n": name}).scalar():
            c.execute(text(f'CREATE DATABASE "{name}"'))
    admin.dispose()


@pytest.fixture(scope="session")
def engine(tmp_path_factory):
    from app.config import get_settings

    settings = get_settings()
    os.environ["DATA_DIR"] = str(tmp_path_factory.mktemp("data"))
    get_settings.cache_clear()
    _ensure_database(settings.database_url)
    from alembic import command
    from alembic.config import Config

    eng = create_engine(settings.database_url)
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE; CREATE SCHEMA public;"))
    cfg = Config(os.path.join(os.path.dirname(__file__), "..", "alembic.ini"))
    cfg.set_main_option("script_location", os.path.join(os.path.dirname(__file__), "..", "migrations"))
    command.upgrade(cfg, "head")
    yield eng
    eng.dispose()


@pytest.fixture
def db_session(engine):
    conn = engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    yield session
    session.close()
    trans.rollback()
    conn.close()


@pytest.fixture
def client(db_session):
    from fastapi.testclient import TestClient

    from contextlib import nullcontext

    from app.db import get_session, get_session_factory
    from app.main import create_app

    app = create_app()
    app.dependency_overrides[get_session] = lambda: db_session
    app.dependency_overrides[get_session_factory] = lambda: (lambda: nullcontext(db_session))
    with TestClient(app) as c:
        yield c


@pytest.fixture
def authed(client):
    r = client.post("/api/login", json={"token": "test-token"})
    assert r.status_code == 200
    return client
