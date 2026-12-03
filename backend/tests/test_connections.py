from sqlalchemy import select

from app.connect import connect_step
from app.models import Reel, ReelLink
from app.pipeline.index import index_step
from tests.fakes import FakeEmbedder


class FakeLinker:
    def __init__(self): self.calls = []

    def explain(self, item, neighbours):
        self.calls.append((item, neighbours))
        return {n["id"]: f"both about {n['title']}" for n in neighbours}


def _items(db, emb):
    out = []
    for code, summary in [("C1", "loss aversion pricing losses"), ("C2", "loss aversion losses shopkeepers"),
                          ("C3", "chocolate cake recipe baking")]:
        r = Reel(source_key=code, url="u", status="ready", title=code, summary=summary); db.add(r); db.flush()
        index_step(db, r, emb); out.append(r)
    return out


def test_connect_step_stores_reasons_for_close_neighbours(db_session):
    emb = FakeEmbedder()
    a, b, c = _items(db_session, emb)
    fl = FakeLinker()
    connect_step(db_session, a, fl)
    links = db_session.scalars(select(ReelLink).where(ReelLink.reel_id == a.id)).all()
    assert [(l.other_id, l.reason) for l in links] == [(b.id, "both about C2")]
    connect_step(db_session, a, fl)  # idempotent
    assert len(db_session.scalars(select(ReelLink).where(ReelLink.reel_id == a.id)).all()) == 1


def test_no_call_without_neighbours(db_session):
    emb = FakeEmbedder()
    r = Reel(source_key="lonely", url="u", status="ready", title="x", summary="quantum chromodynamics"); db_session.add(r); db_session.flush()
    index_step(db_session, r, emb)
    fl = FakeLinker()
    connect_step(db_session, r, fl)
    assert fl.calls == []


def test_related_api_includes_reason_both_directions(authed, db_session):
    emb = FakeEmbedder()
    a, b, c = _items(db_session, emb)
    db_session.add(ReelLink(reel_id=a.id, other_id=b.id, reason="same bias, different angle", score=0.9)); db_session.flush()
    rel_a = authed.get(f"/api/reels/{a.id}/related").json()["items"]
    assert rel_a[0]["id"] == b.id and rel_a[0]["link_reason"] == "same bias, different angle"
    rel_b = authed.get(f"/api/reels/{b.id}/related").json()["items"]
    assert rel_b[0]["id"] == a.id and rel_b[0]["link_reason"] == "same bias, different angle"


def test_reprocess_links_items_that_have_no_connections_yet(db_session, tmp_path):
    from app.pipeline.steps import process_reel
    from tests.fakes import make_deps

    class Linker:
        def __init__(self): self.calls = 0
        def explain(self, item, neighbours): self.calls += 1; return {}
    r = Reel(source_key="ig:LK", url="https://www.instagram.com/reel/LK/", status="queued", current_step="understand",
             processed_at=__import__("datetime").datetime.now(__import__("datetime").timezone.utc))
    db_session.add(r); db_session.flush()
    other = Reel(source_key="ig:LO", url="u", status="ready", title="Loss aversion in pricing",
                 summary="People fear losses more than they value gains."); db_session.add(other); db_session.flush()
    index_step(db_session, other, FakeEmbedder())
    deps = make_deps(tmp_path); deps.linker = Linker()
    process_reel(db_session, r.id, deps)
    assert deps.linker.calls == 1  # reprocessed, but had no connections yet
    db_session.add(ReelLink(reel_id=r.id, other_id=other.id, reason="x")); db_session.flush()
    r.status, r.current_step = "queued", "understand"; db_session.flush()
    process_reel(db_session, r.id, deps)
    assert deps.linker.calls == 1  # already connected — no new Claude call on reprocess
