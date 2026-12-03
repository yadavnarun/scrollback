from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app.models import Job, Reel, Topic, TopicSuggestion
from app.tidy import maintenance_due, suggest_merges


class FakeSuggester:
    def __init__(self, out): self.out, self.seen = out, None

    def suggest(self, topics):
        self.seen = topics
        return self.out


def _topics(db, names):
    ts = [Topic(name=n) for n in names]
    db.add_all(ts); db.flush()
    for i, t in enumerate(ts):
        db.add(Reel(source_key=f"tm{i}", url="u", status="ready", topics=[t]))
    db.flush()
    return {t.name: t for t in ts}


def test_suggest_merges_stores_valid_pairs_only(db_session):
    ts = _topics(db_session, ["Social Media", "Online Video History", "Travel"])
    fs = FakeSuggester([{"from": "Online Video History", "into": "Social Media", "reason": "same shelf"},
                        {"from": "Nope", "into": "Travel", "reason": "x"},
                        {"from": "Travel", "into": "Travel", "reason": "self"}])
    n = suggest_merges(db_session, fs)
    rows = db_session.scalars(select(TopicSuggestion).where(TopicSuggestion.status == "pending")).all()
    assert n == 1 and len(rows) == 1
    assert (rows[0].from_id, rows[0].into_id, rows[0].status) == (ts["Online Video History"].id, ts["Social Media"].id, "pending")
    assert {t["name"] for t in fs.seen} == {"Social Media", "Online Video History", "Travel"}


def test_accept_merges_and_dismiss(authed, db_session):
    ts = _topics(db_session, ["A", "B", "C", "D"])
    s1 = TopicSuggestion(from_id=ts["A"].id, into_id=ts["B"].id, reason="r1")
    s2 = TopicSuggestion(from_id=ts["C"].id, into_id=ts["D"].id, reason="r2")
    db_session.add_all([s1, s2]); db_session.flush()
    listed = authed.get("/api/topic-suggestions").json()
    assert {x["from_name"] for x in listed} == {"A", "C"}
    assert authed.post(f"/api/topic-suggestions/{s1.id}", json={"action": "accept"}).status_code == 200
    db_session.expire_all()
    assert db_session.get(Topic, ts["A"].id) is None
    assert authed.post(f"/api/topic-suggestions/{s2.id}", json={"action": "dismiss"}).json()["status"] == "dismissed"
    assert authed.get("/api/topic-suggestions").json() == []


def test_maintenance_due_weekly(db_session):
    _topics(db_session, [f"T{i}" for i in range(6)])
    assert maintenance_due(db_session) is True
    db_session.add(TopicSuggestion(from_id=None, into_id=None, reason="marker", status="run",
                                   created_at=datetime.now(timezone.utc) - timedelta(days=2)))
    db_session.flush()
    assert maintenance_due(db_session) is False


def test_run_now_enqueues(authed, db_session):
    assert authed.post("/api/topic-suggestions/run").status_code == 202
    assert db_session.scalar(select(Job).where(Job.kind == "suggest_merges")) is not None
