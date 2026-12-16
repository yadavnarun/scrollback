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


def pytest_collection_modifyitems(config, items):
    """`@pytest.mark.mlx` tests need MLX Whisper, which exists only on Apple Silicon Macs: skip them elsewhere."""
    from app.pipeline.transcribers import MlxWhisperEngine

    why = MlxWhisperEngine().available()
    if why:
        skip = pytest.mark.skip(reason=why)
        for item in items:
            if "mlx" in item.keywords:
                item.add_marker(skip)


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


def _owner_defaults(session, flush_context, instances):
    """Test convenience for the single-owner tests written before members existed: rows a test adds directly
    (not through the API) without an owner belong to the instance owner, as every existing row does after migration
    0021 — a Reel with no vault goes into the owner's personal vault, per-user rows get the owner's user_id, a
    Digest the personal vault. App code always sets these itself (the API files a new reel in the same flush), and
    the multi-user tests set them explicitly."""
    from app.models import (Collection, Conversation, Digest, Event, Practice, Profile, PushSubscription, Reel,
                            ReviewCard, UserNote, VaultItem)
    from app.vaults import instance_owner_id, personal_vault_id

    new = list(session.new)
    orphans = [o for o in new if isinstance(o, Reel) and not o.vault_items]
    per_user = [o for o in new if isinstance(o, (Collection, Conversation, Event, Practice, Profile, PushSubscription,
                                                 ReviewCard, UserNote)) and o.user_id is None]
    digests = [o for o in new if isinstance(o, Digest) and o.vault_id is None]
    if not (orphans or per_user or digests):
        return
    owner = instance_owner_id(session)
    vid = personal_vault_id(session, owner)
    for r in orphans:
        extra = {"added_at": r.created_at} if r.created_at is not None else {}  # as migration 0021 files them
        r.vault_items.append(VaultItem(vault_id=vid, added_by=owner, **extra))
    for o in per_user:
        o.user_id = owner
    for d in digests:
        d.vault_id = vid


@pytest.fixture
def db_session(engine):
    from sqlalchemy import event

    conn = engine.connect()
    trans = conn.begin()
    session = Session(bind=conn, join_transaction_mode="create_savepoint")
    event.listen(session, "before_flush", _owner_defaults)
    yield session
    session.close()
    trans.rollback()
    conn.close()


@pytest.fixture(autouse=True)
def _reset_rate_limits():
    from app.auth import limiter

    limiter.reset()
    yield


@pytest.fixture(autouse=True)
def _reset_search_models():
    """The app's lifespan (TestClient as a context manager) records the search models: don't let one test's choice
    leak into the next."""
    from app import search_models
    from app.models import EMBED_DIM

    yield
    search_models._active.clear()
    search_models._use_dim(EMBED_DIM)


@pytest.fixture
def owner_id(db_session):
    from app.vaults import instance_owner_id

    return instance_owner_id(db_session)


@pytest.fixture
def owner_vault(db_session, owner_id):
    """The instance owner's personal vault id (where every pre-members save lives)."""
    from app.vaults import personal_vault_id

    return personal_vault_id(db_session, owner_id)


@pytest.fixture
def member(db_session, client):
    """Make a second user and return a helper that signs a fresh TestClient in as them (via a PAT)."""
    from app.vaults import create_user

    def make(name="Member"):
        from fastapi.testclient import TestClient

        from app.auth import PAT_PREFIX, new_token, token_hash
        from app.models import ApiToken

        u = create_user(db_session, name)
        token = new_token(PAT_PREFIX)
        db_session.add(ApiToken(user_id=u.id, name="test", token_hash=token_hash(token), prefix=token[:10]))
        db_session.flush()
        c = TestClient(client.app)
        c.headers["Authorization"] = f"Bearer {token}"
        return u, c
    return make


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
