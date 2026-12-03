from app.models import EMBED_DIM, Chunk, Insight, Reel
from app.pipeline.index import FastEmbedder, index_step
from app.search import hybrid_search
from tests.fakes import FakeEmbedder


def test_embedding_dim_is_e5_large():
    assert EMBED_DIM == 1024


def test_e5_prefixes(monkeypatch):
    seen = []

    class M:
        def embed(self, texts):
            seen.extend(texts)
            return [[0.0] * 3 for _ in texts]
    e = FastEmbedder("intfloat/multilingual-e5-large")
    FastEmbedder._models["intfloat/multilingual-e5-large"] = M()
    e.embed(["hello"], kind="query"); e.embed(["doc"], kind="passage")
    assert seen == ["query: hello", "passage: doc"]


class GateReranker:
    """Scores 5 for texts containing 'loss', -10 otherwise."""
    def score(self, query, texts):
        return [5.0 if "loss" in t else -10.0 for t in texts]


def _add(db, emb, key, title, summary, substance=True):
    r = Reel(source_key=key, url="u", status="ready", title=title, summary=summary)
    if substance:  # meaning-only matches need an item with a real (non-trivia) key point
        r.insights = [Insight(position=0, text=summary, importance="supporting")]
    db.add(r); db.flush()
    index_step(db, r, emb)
    return r


def test_reranker_gate_drops_irrelevant_semantic_hits(db_session):
    emb = FakeEmbedder(synonyms={"fear": "loss", "dread": "loss"})
    a = _add(db_session, emb, "G1", "Pricing", "loss aversion loss")
    b = _add(db_session, emb, "G2", "Dread", "dread dread of something unrelated")
    hits = hybrid_search(db_session, emb, "fear", reranker=GateReranker())
    assert [h.reel_id for h in hits] == [a.id]


def test_keyword_match_survives_gate(db_session):
    emb = FakeEmbedder()
    r = _add(db_session, emb, "G3", "Roman roads", "volcanic ash concrete")
    hits = hybrid_search(db_session, emb, "volcanic ash", reranker=GateReranker())
    assert [h.reel_id for h in hits] == [r.id]


def test_reindex_missing_embeddings(db_session):
    from app.pipeline.index import reindex_missing
    emb = FakeEmbedder()
    r = _add(db_session, emb, "G4", "t", "s")
    db_session.query(Chunk).filter(Chunk.reel_id == r.id).update({Chunk.embedding: None}); db_session.flush()
    assert reindex_missing(db_session, emb) == 1
    assert all(c.embedding is not None for c in db_session.query(Chunk).filter(Chunk.reel_id == r.id))


def test_gate_scores_title_and_summary_not_raw_chunks(db_session):
    seen = []

    class Spy:
        def score(self, query, texts):
            seen.extend(texts)
            return [0.0 for _ in texts]
    emb = FakeEmbedder(synonyms={"fear": "loss"})
    _add(db_session, emb, "G5", "Loss", "loss loss loss")
    hybrid_search(db_session, emb, "fear", reranker=Spy())
    assert seen and seen[0].startswith("Loss. loss loss loss")


def test_related_respects_configured_distance(authed, db_session, monkeypatch):
    from app.config import get_settings
    emb = FakeEmbedder()
    a = _add(db_session, emb, "RL1", "loss aversion pricing", "loss aversion pricing losses")
    b = _add(db_session, emb, "RL2", "loss aversion shops", "loss aversion losses shopkeepers")
    monkeypatch.setattr(get_settings(), "related_max_distance", 0.0001)
    assert authed.get(f"/api/reels/{a.id}/related").json()["items"] == []
    monkeypatch.setattr(get_settings(), "related_max_distance", 0.75)
    assert [x["id"] for x in authed.get(f"/api/reels/{a.id}/related").json()["items"]] == [b.id]


class Logits:
    """A cross-encoder stand-in returning fixed logits per title word."""
    def __init__(self, by_word):
        self.by_word = by_word

    def score(self, query, texts):
        return [next((v for w, v in self.by_word.items() if w in t), -11.0) for t in texts]


def test_empty_items_never_match_by_meaning_alone(db_session, monkeypatch):
    """Audit: 'zzqxj nothing here' returned "Blank red image" — near-empty items sit close to every query."""
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "search_max_distance", 0.75)
    emb = FakeEmbedder(synonyms={"zzqxj": "nothing"})
    _add(db_session, emb, "E1", "Blank red image", "nothing nothing here", substance=False)
    hits = hybrid_search(db_session, emb, "zzqxj", reranker=Logits({"Blank": 0.0}))
    assert hits == []  # so the app can show its "no results → Ask about it" state


def test_keyword_hit_keeps_only_strong_meaning_matches(db_session, monkeypatch):
    """Audit: 'twttr' returned the right item plus two unrelated meaning-only ones."""
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "search_max_distance", 0.75)  # the bag-of-words fake is coarser than e5
    emb = FakeEmbedder(synonyms={"twttr": "twitter"})
    exact = _add(db_session, emb, "K1", "Twitter was twttr", "twttr twitter")
    _add(db_session, emb, "K2", "Zoo clip", "twitter zoo elephants")
    hits = hybrid_search(db_session, emb, "twttr", reranker=Logits({"Zoo": -5.0}))
    assert [h.reel_id for h in hits] == [exact.id]


def test_meaning_matches_far_below_the_best_are_dropped(db_session, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "search_max_distance", 0.75)
    emb = FakeEmbedder(synonyms={"compounding": "money", "watch": "money"})
    best = _add(db_session, emb, "M1", "Rule of 72", "money doubling")
    _add(db_session, emb, "M2", "Watch", "money watch")
    hits = hybrid_search(db_session, emb, "compounding", reranker=Logits({"Rule": -2.0, "Watch": -6.0}))
    assert [h.reel_id for h in hits] == [best.id]
