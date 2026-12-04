"""Self-learning signals: server-side records on existing actions, the client batch endpoint, 'not useful' feedback."""
from sqlalchemy import select

from app.learning import MAX_DATA_CHARS, record
from app.models import Collection, Event, Insight, Reel, ReelCollection, ReviewCard, Topic


def _reel(s, key="L1", **kw):
    r = Reel(source_key=key, url="u", status="ready", **({"title": key} | kw))
    s.add(r); s.flush()
    return r


def _insight(s, r, text="Use a vise for small parts", **kw):
    i = Insight(reel_id=r.id, position=0, text=text, question="q?", answer="a", **kw)
    s.add(i); s.flush()
    return i


def _events(s, kind=None):
    q = select(Event).order_by(Event.id)
    return list(s.scalars(q.where(Event.kind == kind) if kind else q))


def test_record_cleans_and_never_raises(db_session):
    r = _reel(db_session)
    ev = record(db_session, "item_dwell", reel_id=r.id, seconds=42, blob="x" * 5000)
    assert ev is not None and ev.data["seconds"] == 42 and len(ev.data["blob"]) == 500
    assert record(db_session, "made_up_kind") is None
    huge = record(db_session, "ask", q=["y" * 400] * 30)
    assert len(str(huge.data)) <= MAX_DATA_CHARS + 50
    # A bad reference must not break the caller's transaction.
    assert record(db_session, "item_open", reel_id=987654321) is None
    db_session.flush()
    assert len(_events(db_session, "item_dwell")) == 1


def test_events_endpoint_filters_kinds_caps_batch_and_drops_unknown_refs(authed, db_session):
    r = _reel(db_session); db_session.commit()
    batch = [{"kind": "item_open", "reel_id": r.id}, {"kind": "item_dwell", "reel_id": r.id, "data": {"seconds": 31}},
             {"kind": "recall_on", "reel_id": r.id},  # server-only kind: not accepted from the client
             {"kind": "search_click", "reel_id": 99999999, "data": {"q": "vise", "position": 2}},
             {"kind": "nonsense"}]
    out = authed.post("/api/events", json={"events": batch}).json()
    assert out == {"recorded": 3, "dropped": 2}
    click = _events(db_session, "search_click")[0]
    assert click.reel_id is None and click.data == {"q": "vise", "position": 2}
    many = authed.post("/api/events", json={"events": [{"kind": "ask", "data": {"q": "x"}}] * 120}).json()
    assert many["recorded"] == 50
    assert authed.post("/api/events", json={"events": [{"kind": "ask"}] * 201}).status_code == 422


def test_events_need_auth(client):
    assert client.post("/api/events", json={"events": []}).status_code == 401


def test_star_grade_and_practice_are_recorded(authed, db_session):
    r = _reel(db_session); i = _insight(db_session, r, kind="tactic", try_it="Clamp it"); db_session.commit()
    authed.post(f"/api/insights/{i.id}/recall", json={"on": True})
    authed.post(f"/api/insights/{i.id}/recall", json={"on": False})
    authed.post(f"/api/insights/{i.id}/recall", json={"on": True})
    card = db_session.scalar(select(ReviewCard).where(ReviewCard.insight_id == i.id))
    authed.post(f"/api/review/{card.id}", json={"grade": "good"})
    pid = authed.post("/api/practice", json={"insight_id": i.id}).json()["id"]
    authed.post(f"/api/practice/{pid}", json={"status": "dropped"})
    kinds = [(e.kind, e.insight_id) for e in _events(db_session)]
    assert kinds == [("recall_on", i.id), ("recall_off", i.id), ("recall_on", i.id), ("recall_grade", i.id),
                     ("practice_planned", i.id), ("practice_dropped", i.id)]
    assert _events(db_session, "recall_grade")[0].data["grade"] == "good"
    assert _events(db_session, "recall_on")[0].data["text"] == i.text


def test_topic_edit_note_and_collections_are_recorded(authed, db_session):
    a, b = Topic(name="Hardware Hacks"), Topic(name="Psychology")
    db_session.add_all([a, b]); db_session.flush()
    r = _reel(db_session); r.topics = [b]
    diy, learn = Collection(name="DIY-x"), Collection(name="Learn-x")
    db_session.add_all([diy, learn]); db_session.flush()
    db_session.add(ReelCollection(reel_id=r.id, collection_id=learn.id, source="ai")); db_session.commit()

    authed.patch(f"/api/reels/{r.id}", json={"topic_ids": [a.id]})
    authed.patch(f"/api/reels/{r.id}", json={"note": "for the workbench build"})
    authed.put(f"/api/reels/{r.id}/collections", json={"ids": [diy.id]})
    t = _events(db_session, "topics_changed")[0]
    assert t.data == {"from": ["Psychology"], "to": ["Hardware Hacks"]} and t.reel_id == r.id
    assert _events(db_session, "note_added")[0].data["text"] == "for the workbench build"
    c = _events(db_session, "collections_set")[0].data
    assert c["accepted"] == [] and c["dropped"] == ["Learn-x"] and c["added"] == ["DIY-x"]
    # Keeping an AI suggestion counts as accepted.
    db_session.add(ReelCollection(reel_id=r.id, collection_id=learn.id, source="ai")); db_session.commit()
    authed.put(f"/api/reels/{r.id}/collections", json={"ids": [diy.id, learn.id]})
    assert _events(db_session, "collections_set")[1].data["accepted"] == ["Learn-x"]


def test_not_useful_suspends_recall_and_undo_restores(authed, db_session):
    r = _reel(db_session); i = _insight(db_session, r)
    i.cards = [ReviewCard()]; db_session.commit()
    out = authed.patch(f"/api/insights/{i.id}", json={"feedback": "not_useful"}).json()
    assert out == {"id": i.id, "feedback": "not_useful", "in_recall": False}
    db_session.refresh(i)
    assert i.feedback == "not_useful" and i.cards[0].suspended
    ev = _events(db_session, "insight_feedback")[0]
    assert ev.data["value"] == "not_useful" and ev.data["card_suspended"] is True and ev.data["text"] == i.text
    undo = authed.patch(f"/api/insights/{i.id}", json={"feedback": None}).json()
    assert undo["feedback"] is None and undo["in_recall"] is True
    assert authed.patch(f"/api/insights/{i.id}", json={"feedback": "meh"}).status_code == 422
    assert authed.patch("/api/insights/99999999", json={"feedback": None}).status_code == 404


def test_undo_does_not_restore_a_card_the_owner_had_unstarred(authed, db_session):
    r = _reel(db_session); i = _insight(db_session, r)
    i.cards = [ReviewCard(suspended=True)]; db_session.commit()
    authed.patch(f"/api/insights/{i.id}", json={"feedback": "not_useful"})
    assert authed.patch(f"/api/insights/{i.id}", json={"feedback": None}).json()["in_recall"] is False


def test_not_useful_survives_reprocess_and_gets_no_card(db_session, tmp_path):
    from app.models import Reel
    from app.pipeline.understand import understand_step
    from app.storage import Storage
    from tests.fakes import FakeAnalyzer, analysis
    r = Reel(source_key="NU", url="u", transcript_original="", transcript_en="", caption="c")
    db_session.add(r); db_session.flush()
    a = analysis(insights=["Losses feel about twice as strong as equal gains.", "Frame discounts as avoiding a loss."])
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(a))
    first = r.insights[0]
    first.feedback = "not_useful"; first.cards = []; db_session.flush()
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(a))
    again = r.insights[0]
    assert again.feedback == "not_useful" and not again.cards
