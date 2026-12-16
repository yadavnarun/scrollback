"""The sample library (app.sample, /api/sample): added into the user's own library next to real items, visibly marked,
and removed again without touching anything real. The embedder is a fake; no model is downloaded."""
from sqlalchemy import func, select

from app import sample
from app.models import Chunk, Collection, Conversation, Digest, Reel, Topic, TopicSynthesis
from tests.fakes import FakeEmbedder


def _real_item(db_session, title="My own save about hooks"):
    from app.models import Insight

    r = Reel(kind="web", source_key="https://example.org/mine", url="https://example.org/mine", title=title,
             summary="Something I saved myself.", status="ready")
    r.insights.append(Insight(position=0, text="A real point.", importance="core", kind="fact"))
    db_session.add(r)
    db_session.flush()
    return r


def _embed_inline(monkeypatch, loaded: bool):
    import app.api.sample as api

    monkeypatch.setattr(api, "embedder_loaded", lambda: loaded)
    monkeypatch.setattr(api, "get_embedder", lambda: FakeEmbedder())
    monkeypatch.setattr(api, "_in_background", lambda fn: fn())


def test_add_and_remove_leaves_real_items_alone(authed, db_session, monkeypatch, owner_id):
    _embed_inline(monkeypatch, loaded=True)
    mine = _real_item(db_session)
    # one the user already has (the default collections), with the same name as a sample's
    real_collection = db_session.scalar(select(Collection).where(Collection.user_id == owner_id,
                                                                 Collection.name == "Projects"))
    if real_collection is None:
        real_collection = Collection(user_id=owner_id, name="Projects")
        db_session.add(real_collection)
        db_session.flush()

    assert authed.get("/api/sample").json() == {"count": 0}
    r = authed.post("/api/sample")
    assert r.status_code == 200 and r.json() == {"count": len(sample.ITEMS), "indexing": False}
    assert authed.get("/api/sample").json()["count"] == len(sample.ITEMS)
    assert authed.post("/api/sample").status_code == 409  # once

    today = authed.get("/api/today").json()
    assert today["just_understood"] and all(c["sample"] for c in today["just_understood"])
    assert today["recall"]["due"] > 0
    listed = authed.get("/api/reels").json()
    cards = listed["items"] if isinstance(listed, dict) else listed
    assert {c["id"]: c["sample"] for c in cards}[mine.id] is False
    sid = next(c["id"] for c in cards if c["sample"])
    assert authed.get(f"/api/reels/{sid}").json()["sample"] is True
    assert db_session.scalar(select(func.count()).select_from(Chunk).where(Chunk.embedding.is_(None))) == 0

    r = authed.delete("/api/sample")
    assert r.status_code == 200 and r.json() == {"removed": len(sample.ITEMS)}
    assert db_session.get(Reel, mine.id) is not None and db_session.get(Reel, mine.id).insights
    assert db_session.get(Collection, real_collection.id) is not None  # theirs, not ours
    assert not db_session.scalar(select(func.count()).select_from(Reel).where(Reel.source_key.startswith("sample:")))
    assert not db_session.scalar(select(func.count()).select_from(Conversation))
    assert not db_session.scalar(select(func.count()).select_from(Collection).where(
        Collection.description == sample.SAMPLE_COLLECTION))
    assert not db_session.scalar(select(func.count()).select_from(TopicSynthesis))
    assert not db_session.scalar(select(func.count()).select_from(Topic).where(Topic.name == "Cooking"))
    assert authed.get("/api/sample").json() == {"count": 0}


def test_an_existing_digest_is_kept(authed, db_session, monkeypatch, owner_vault):
    from app.sample import this_week

    _embed_inline(monkeypatch, loaded=True)
    db_session.add(Digest(vault_id=owner_vault, week_start=this_week(), item_count=1, citations=[], markdown="Mine"))
    db_session.flush()
    authed.post("/api/sample")
    authed.delete("/api/sample")
    assert [d.markdown for d in db_session.scalars(select(Digest))] == ["Mine"]


def test_without_the_model_it_embeds_later(authed, db_session, monkeypatch):
    """Fresh install: the embedding model is still downloading, so the sample is added at once and embedded after."""
    import app.api.sample as api

    calls = []
    monkeypatch.setattr(api, "embedder_loaded", lambda: False)
    monkeypatch.setattr(api, "get_embedder", lambda: FakeEmbedder())
    monkeypatch.setattr(api, "_in_background", calls.append)
    assert authed.post("/api/sample").json()["indexing"] is True
    assert db_session.scalar(select(func.count()).select_from(Chunk).where(Chunk.embedding.is_(None))) > 0
    assert len(calls) == 1
    calls[0]()  # the model arrived
    assert db_session.scalar(select(func.count()).select_from(Chunk).where(Chunk.embedding.is_(None))) == 0


def test_each_user_has_their_own(member, authed, monkeypatch, db_session):
    _embed_inline(monkeypatch, loaded=True)
    _, bob = member("Bob")
    assert authed.post("/api/sample").status_code == 200
    assert bob.post("/api/sample").status_code == 200  # no clash with the owner's copy
    assert bob.get("/api/sample").json()["count"] == len(sample.ITEMS)
    bob.delete("/api/sample")
    assert authed.get("/api/sample").json()["count"] == len(sample.ITEMS)
    assert bob.get("/api/sample").json()["count"] == 0
