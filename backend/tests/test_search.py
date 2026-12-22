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


class CountingReranker:
    """Relevant = the item's title says so; remembers how many texts it was given."""

    def __init__(self):
        self.read = 0

    def score(self, query, texts):
        self.read += len(texts)
        return [1.0 if "relevant" in t else -9.0 for t in texts]


def _near(s, emb, n, monkeypatch, relevant=()):
    """n items close in meaning to "fear" (no shared word), best match first."""
    from app import search as search_mod

    monkeypatch.setattr(search_mod, "has_substance", lambda: Reel.id.is_not(None), raising=False)
    out = []
    for i in range(n):
        name = "relevant" if i in relevant else "other"
        out.append(_add(s, emb, f"N{i}", name, "loss " * 40 + "pad " * i, insights=["loss"]))
    return out


def test_reranker_stops_once_a_batch_has_nothing_relevant(db_session, monkeypatch):
    from app.search import GATE_BATCH

    emb, rr = FakeEmbedder(synonyms={"fear": "loss"}), CountingReranker()
    items = _near(db_session, emb, 3 * GATE_BATCH, monkeypatch, relevant=range(3 * GATE_BATCH))
    assert len(hybrid_search(db_session, emb, "fear", limit=30, reranker=rr)) == 30 and rr.read > GATE_BATCH
    for r in items:
        r.title = "other"
    db_session.flush()
    rr.read = 0
    assert hybrid_search(db_session, emb, "fear", limit=30, reranker=rr) == [] and rr.read == GATE_BATCH


def test_excerpt_shows_the_searched_word():
    from app.search import excerpt

    long = "word " * 100 + "then the cooking starts " + "tail " * 100
    assert excerpt("short cooking text", "cooking") == "short cooking text"
    assert excerpt(long, "Cooking").startswith("...") and "cooking" in excerpt(long, "Cooking")[:90]
    assert excerpt(long, "absent") == long[:300] == excerpt(long, "+ -")


def test_reranker_remembers_scores_and_keeps_the_order_asked_for():
    from app.pipeline.index import CrossEncoderReranker

    asked = []

    class Model:
        def rerank(self, query, texts, batch_size):
            asked.append(list(texts))
            return [float(len(t)) for t in texts]

    rr = CrossEncoderReranker("test-model")
    rr._models["test-model"] = Model()
    try:
        assert rr.score("q", ["ccc", "a", "bb", "a"]) == [3, 1, 2, 1] and asked == [["a", "bb", "ccc"]]
        assert rr.score("q", ["dddd", "bb"]) == [4, 2] and asked[1:] == [["dddd"]]  # only the new one is read
        assert rr.score("other", ["a"]) == [1] and len(asked) == 3
        rr.REMEMBER = 0
        assert rr.score("z", ["a", "bb"]) == [1, 2] and not rr._known
    finally:
        del rr._models["test-model"]


def test_quick_search_returns_word_matches_without_any_model(authed, db_session, monkeypatch):
    from app.api import search as search_api

    emb = FakeEmbedder(synonyms={"fear": "loss"})
    r = _add(db_session, emb, "Q1", "Fear of heights", "Why ledges feel scary")
    _add(db_session, emb, "Q2", "Pricing", "loss aversion loss loss")

    def boom():
        raise AssertionError("quick search must not load a model")
    for name in ("get_embedder", "get_reranker", "get_translator"):
        monkeypatch.setattr(search_api, name, boom)
    items = authed.get("/api/search", params={"q": "fear", "quick": True}).json()["items"]
    assert [i["id"] for i in items] == [r.id]


def test_card_list_does_not_query_per_item(authed, db_session):
    from sqlalchemy import event

    emb, seen = FakeEmbedder(), []
    event.listen(db_session.connection(), "before_cursor_execute", lambda *a: seen.append(a[2]))

    def queries(n):
        for i in range(n):
            _add(db_session, emb, f"C{n}-{i}", f"Item {i}", "text")
        db_session.flush()
        db_session.expunge_all()  # as a request sees it: nothing loaded yet
        seen.clear()
        assert len(authed.get("/api/reels").json()["items"]) >= n
        return len(seen)
    queries(1)  # settles one-off work (the session's last-used time)
    assert queries(2) == queries(12), seen


def test_search_api(authed, db_session, monkeypatch):
    from app.api import search as search_api

    emb = FakeEmbedder()
    monkeypatch.setattr(search_api, "get_embedder", lambda: emb)
    r = _add(db_session, emb, "S7", "Roman roads", "roads built to last")
    items = authed.get("/api/search", params={"q": "roman roads"}).json()["items"]
    assert items[0]["id"] == r.id and items[0]["snippet"]
    assert authed.get("/api/search", params={"q": "  "}).json()["items"] == []
