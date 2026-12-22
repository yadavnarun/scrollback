"""Which local search models this install uses: the embedding model (search by meaning, related items, connections)
and the reranker (the relevance gate on meaning-only matches).

The vectors stored in `chunks.embedding` only make sense next to the model that made them, so a release that changes
the default embedding model must not swap it under an existing library. The models in use are therefore recorded in
the database (`app_meta`) the first time an install starts with this code (`sync`, run by the API and every worker at
start-up). The reranker isn't tied to anything stored, so it is simply RERANK_MODEL or the current default; only the
embedding model is recorded:

- an install that already had items when it upgraded (migration 0025 marks it) keeps the model it was using: the
  old default (LEGACY), or EMBED_MODEL when that was set;
- a new install records the current default (app.config).

From then on the recorded model is used, whatever later releases make the default. Setting EMBED_MODEL
explicitly switches: the stored vectors are dropped (and the column resized when
the new model's vectors have another size) and the worker re-embeds the library in the background (its start-up and
hourly maintenance run `reindex_all_missing`); search by words keeps working meanwhile.

Processes that never ran `sync` (tests, one-off scripts) use the configured models.
"""
from __future__ import annotations

import logging

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.config import get_settings

log = logging.getLogger("reel.models")

KEYS = ("embed_model",)
LEGACY_MARK = "search_models_legacy"  # set by migration 0025 on installs that already had items
# The default up to 0.4: what an install that has items but no record was using.
LEGACY = {"embed_model": "intfloat/multilingual-e5-large"}
LOCK = 0x5C801BAD  # one sync at a time (the API and the workers start together)

_active: dict[str, str] = {}


def embed_model(settings=None) -> str:
    return _active.get("embed_model") or (settings or get_settings()).embed_model


def rerank_model(settings=None) -> str:
    return _active.get("rerank_model") or (settings or get_settings()).rerank_model


def explicit(key: str, settings=None) -> str | None:
    """The model set in the environment / backend/.env, or None when it's left to the default."""
    s = settings or get_settings()
    return getattr(s, key) if key in s.model_fields_set else None


def recorded(session: Session) -> dict[str, str]:
    return dict(session.execute(text("SELECT key, value FROM app_meta WHERE key = ANY(:k)"), {"k": list(KEYS)}).all())


def column_dim(session: Session) -> int:
    return session.execute(text("SELECT atttypmod FROM pg_attribute "
                                "WHERE attrelid = 'chunks'::regclass AND attname = 'embedding'")).scalar()


def _record(session: Session, key: str, value: str) -> None:
    session.execute(text("INSERT INTO app_meta (key, value) VALUES (:k, :v) "
                         "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now()"),
                    {"k": key, "v": value})


def _resize(session: Session, dim: int) -> None:
    """Make chunks.embedding hold `dim`-sized vectors. Drops every stored vector (they're re-embedded)."""
    session.execute(text("DROP INDEX IF EXISTS ix_chunks_embedding"))
    session.execute(text(f"ALTER TABLE chunks ALTER COLUMN embedding TYPE vector({int(dim)}) USING NULL"))
    session.execute(text("CREATE INDEX ix_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops)"))


def _use_dim(dim: int) -> None:
    """The ORM writes vectors as vector(N): follow the column."""
    from app.models import Chunk

    Chunk.__table__.c.embedding.type.dim = dim


def sync(session: Session, settings=None) -> dict[str, str]:
    """Record the models on first start, apply an explicit switch, and make this process use the recorded models.
    Commits. Returns the models in use."""
    from app.pipeline.index import embed_dim

    s = settings or get_settings()
    session.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": LOCK})
    have = recorded(session)
    existing = bool(session.execute(text("SELECT EXISTS (SELECT 1 FROM app_meta WHERE key = :k)"),
                                    {"k": LEGACY_MARK}).scalar())
    active: dict[str, str] = {"rerank_model": s.rerank_model}
    switched = False
    for key in KEYS:
        want, was = explicit(key, s), have.get(key)
        if was is None:  # first start with this code
            now = want or (LEGACY[key] if existing else getattr(s, key))
        else:
            now = want or was
        if now != was:
            _record(session, key, now)
            if was is not None:
                switched = True
                log.warning("embedding model changed from %s to %s: the library will be re-embedded", was, now)
        active[key] = now
    dim, col = embed_dim(active["embed_model"]), column_dim(session)
    if dim and dim != col:
        _resize(session, dim)  # drops the old vectors too
        col = dim
    elif switched:
        session.execute(text("UPDATE chunks SET embedding = NULL WHERE embedding IS NOT NULL"))
    session.commit()
    _use_dim(col)
    _active.update(active)
    return dict(active)


def sync_at_startup(attempts: int = 5, wait: float = 2.0) -> dict[str, str] | None:
    """`sync` with the app's database, retried a few times (the database restarting, a lock timeout): a process that
    skipped it would embed with the configured default instead of the install's recorded model. If it still fails
    (no database, tables missing), the configured models are used."""
    import time

    from app.db import session_factory

    for attempt in range(1, attempts + 1):
        try:
            with session_factory()() as session:
                active = sync(session)
            log.info("search models: %s", ", ".join(active.values()))
            return active
        except Exception:  # noqa: BLE001
            if attempt == attempts:
                log.exception("couldn't read the recorded search models; using the configured ones")
                return None
            log.warning("couldn't read the recorded search models (attempt %s of %s); retrying", attempt, attempts)
            time.sleep(wait * attempt)
