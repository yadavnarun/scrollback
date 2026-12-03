from app.models import Insight, Reel
from app.pipeline.index import index_step
from app.search import hybrid_search
from tests.fakes import FakeEmbedder


def _add(s, emb, code, title, summary, status="ready", insights=()):
    r = Reel(source_key=code, url="u", title=title, summary=summary, status=status)
    r.insights = [Insight(position=i, text=t) for i, t in enumerate(insights)]
    s.add(r); s.flush()
    index_step(s, r, emb)
    return r


def test_keyword_match_with_snippet(db_session):
    emb = FakeEmbedder()
    r = _add(db_session, emb, "S1", "Roman roads", "How Romans built roads that lasted.", insights=["Concrete with volcanic ash"])
    _add(db_session, emb, "S2", "Chocolate cake", "A recipe.")
    hits = hybrid_search(db_session, emb, "volcanic ash")
    assert hits[0].reel_id == r.id and "volcanic" in hits[0].snippet.lower()


def test_semantic_match_without_shared_words(db_session):
    emb = FakeEmbedder(synonyms={"fear": "loss", "losing": "loss"})
    r = _add(db_session, emb, "S3", "Pricing", "loss aversion loss loss")
    hits = hybrid_search(db_session, emb, "fear losing")
    assert [h.reel_id for h in hits] == [r.id]


def test_excludes_not_ready(db_session):
    emb = FakeEmbedder()
    _add(db_session, emb, "S4", "Roman roads", "roads", status="failed")
    assert hybrid_search(db_session, emb, "roman roads") == []


def test_unrelated_query_returns_nothing(db_session):
    emb = FakeEmbedder()
    _add(db_session, emb, "S5", "Roman roads", "roads")
    assert hybrid_search(db_session, emb, "quantum chromodynamics") == []


def test_one_hit_per_reel(db_session):
    emb = FakeEmbedder()
    r = _add(db_session, emb, "S6", "Hooks", "hooks hooks", insights=["hooks matter", "first hooks"])
    hits = hybrid_search(db_session, emb, "hooks")
    assert [h.reel_id for h in hits] == [r.id]


def test_search_api(authed, db_session, monkeypatch):
    from app.api import search as search_api

    emb = FakeEmbedder()
    monkeypatch.setattr(search_api, "get_embedder", lambda: emb)
    r = _add(db_session, emb, "S7", "Roman roads", "roads built to last")
    items = authed.get("/api/search", params={"q": "roman roads"}).json()["items"]
    assert items[0]["id"] == r.id and items[0]["snippet"]
    assert authed.get("/api/search", params={"q": "  "}).json()["items"] == []
