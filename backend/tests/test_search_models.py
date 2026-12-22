"""Which search models an install uses (app.search_models): new installs get the (small) defaults, existing libraries
keep the models their vectors were made with, and an explicit EMBED_MODEL switch re-embeds the library."""
import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, select, text

from app import search_models as sm
from app.config import Settings
from app.models import Chunk, Insight, Reel
from app.pipeline.index import index_step, reindex_missing
from tests.fakes import FakeEmbedder

LARGE, LARGE_INT8, SMALL_INT8 = ("intfloat/multilingual-e5-large", "intfloat/multilingual-e5-large-int8",
                                 "intfloat/multilingual-e5-small-int8")


def settings(**kw) -> Settings:
    return Settings(_env_file=None, **kw)


@pytest.fixture
def db(db_session):
    db_session.execute(text("DELETE FROM app_meta"))
    return db_session


def _item(db, key="SM1"):
    r = Reel(source_key=key, url="u", status="ready", title="Zone 2", summary="easy cardio you can talk through")
    r.insights = [Insight(position=0, text="talk test", importance="core")]
    db.add(r)
    db.flush()
    index_step(db, r, FakeEmbedder())
    return r


def _vectors(db, reel) -> list:
    return list(db.scalars(select(Chunk.embedding).where(Chunk.reel_id == reel.id)))


def _legacy_install(db):
    db.execute(text("INSERT INTO app_meta (key, value) VALUES (:k, 'yes')"), {"k": sm.LEGACY_MARK})


def test_defaults_are_the_small_int8_models():
    s = settings()
    assert (s.embed_model, s.rerank_model) == (LARGE_INT8, "BAAI/bge-reranker-v2-m3-int8")


def test_a_new_install_records_the_defaults(db):
    active = sm.sync(db, settings())
    assert active == {"embed_model": LARGE_INT8, "rerank_model": "BAAI/bge-reranker-v2-m3-int8"}
    assert sm.recorded(db) == {"embed_model": LARGE_INT8}
    assert sm.embed_model() == LARGE_INT8 and sm.rerank_model() == "BAAI/bge-reranker-v2-m3-int8"


def test_an_existing_library_keeps_its_embedding_model_and_gets_the_lighter_reranker(db):
    _legacy_install(db)
    r = _item(db)
    active = sm.sync(db, settings())
    assert sm.LEGACY == {"embed_model": LARGE}
    assert active == {"embed_model": LARGE, "rerank_model": "BAAI/bge-reranker-v2-m3-int8"}
    assert sm.embed_model() == LARGE  # not the new default
    assert all(v is not None for v in _vectors(db, r))  # nothing to re-embed


def test_an_existing_library_with_its_own_model_keeps_it(db):
    _legacy_install(db)
    r = _item(db)
    assert sm.sync(db, settings(embed_model=LARGE_INT8))["embed_model"] == LARGE_INT8
    assert all(v is not None for v in _vectors(db, r))


def test_recorded_models_outlive_a_change_of_default(db):
    sm.sync(db, settings())
    r = _item(db)
    later = settings()
    later.__dict__["embed_model"] = "some/future-default"  # a later release's default (not set by the user)
    assert "embed_model" not in later.model_fields_set
    assert sm.sync(db, later)["embed_model"] == LARGE_INT8
    assert all(v is not None for v in _vectors(db, r))


def test_setting_embed_model_switches_and_re_embeds(db):
    _legacy_install(db)
    r = _item(db)
    sm.sync(db, settings())
    assert sm.sync(db, settings(embed_model=LARGE_INT8))["embed_model"] == LARGE_INT8
    assert sm.recorded(db)["embed_model"] == LARGE_INT8
    assert all(v is None for v in _vectors(db, r))  # stale vectors dropped: they belong to the old model
    assert reindex_missing(db, FakeEmbedder()) == 1  # the worker's maintenance fills them in again
    assert all(v is not None for v in _vectors(db, r))
    sm.sync(db, settings(embed_model=LARGE_INT8))  # same setting on the next start: nothing happens
    assert all(v is not None for v in _vectors(db, r))


def test_switching_to_a_model_with_other_dimensions_resizes_the_column(db):
    r = _item(db)
    sm.sync(db, settings())
    sm.sync(db, settings(embed_model=SMALL_INT8))
    assert sm.column_dim(db) == 384
    assert all(v is None for v in _vectors(db, r))
    db.add(Chunk(reel_id=r.id, kind="note", text="x", embedding=[0.1] * 384))  # the ORM writes vector(384) now
    db.flush()


def test_switching_the_reranker_needs_no_re_embedding(db):
    r = _item(db)
    sm.sync(db, settings())
    assert sm.sync(db, settings(rerank_model="BAAI/bge-reranker-v2-m3"))["rerank_model"] == "BAAI/bge-reranker-v2-m3"
    assert all(v is not None for v in _vectors(db, r))


def test_without_a_sync_the_configured_models_are_used():
    assert sm.embed_model() == Settings().embed_model
    assert sm.embed_model(settings(embed_model="x/y")) == "x/y"


def test_model_warmup_downloads_the_recorded_models(tmp_path):
    from app import model_warmup as mw

    s = Settings(_env_file=None, data_dir=tmp_path / "d", model_cache_dir=tmp_path / "m",
                 pipeline={"steps": {"visual": {"enabled": False}, "transcribe": {"engine": "api"}}})
    small = {m.key: m.size for m in mw.plan(s)}
    assert small["embedder"] < mw.GB and small["reranker"] < mw.GB
    sm._active.update(sm.LEGACY)  # an existing install
    big = {m.key: m.size for m in mw.plan(s)}
    assert big["embedder"] > 2 * mw.GB and big["reranker"] < mw.GB


def test_extra_embedders_are_known_to_fastembed():
    from app.model_warmup import _fastembed_description
    from app.pipeline.index import EXTRA_EMBEDDERS, embed_dim

    for name, (repo, _, dim, _) in EXTRA_EMBEDDERS.items():
        _, desc = _fastembed_description("embed", name)
        assert desc.sources.hf == repo and embed_dim(name) == dim
    assert embed_dim(LARGE) == 1024


def test_migration_marks_installs_that_already_had_items(engine):
    """0025 marks a database that had items before it (so it keeps its models) and leaves a fresh one unmarked."""
    from alembic import command
    from alembic.config import Config

    backend = Path(__file__).resolve().parent.parent
    admin = create_engine(engine.url.set(database="reel"), isolation_level="AUTOCOMMIT")
    for had_items in (True, False):
        name = f"reel_sm_{os.getpid()}_{int(had_items)}"
        with admin.connect() as c:
            c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
            c.execute(text(f'CREATE DATABASE "{name}"'))
        eng = create_engine(engine.url.set(database=name))
        try:
            with eng.begin() as conn:
                cfg = Config(str(backend / "alembic.ini"))
                cfg.set_main_option("script_location", str(backend / "migrations"))
                cfg.attributes["connection"] = conn
                command.upgrade(cfg, "0024")
                if had_items:
                    conn.execute(text("INSERT INTO reels (source_key) VALUES ('old-item')"))
                command.upgrade(cfg, "0025")
                marks = conn.execute(text("SELECT key FROM app_meta")).scalars().all()
            assert marks == ([sm.LEGACY_MARK] if had_items else [])
        finally:
            eng.dispose()
            with admin.connect() as c:
                c.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
    admin.dispose()


def test_startup_sync_retries_a_passing_failure(monkeypatch):
    calls = []

    def flaky(session):
        calls.append(1)
        if len(calls) < 3:
            raise RuntimeError("database restarting")
        return {"embed_model": "e", "rerank_model": "r"}

    monkeypatch.setattr(sm, "sync", flaky)
    assert sm.sync_at_startup(wait=0) == {"embed_model": "e", "rerank_model": "r"} and len(calls) == 3
    calls.clear()
    monkeypatch.setattr(sm, "sync", lambda session: (calls.append(1), (_ for _ in ()).throw(RuntimeError("down")))[1])
    assert sm.sync_at_startup(attempts=2, wait=0) is None and len(calls) == 2
