from datetime import datetime, timedelta, timezone

from app.models import Insight, Reel, ReviewCard


def _card(db, key, due, at_s=None, video=None, **reel):
    r = Reel(source_key=f"ig:{key}", url="https://x/u", status="ready", title="Item", video_path=video, **reel)
    db.add(r); db.flush()
    i = Insight(reel_id=r.id, position=0, text=f"insight {key}", importance="core", question=f"Q {key}?",
                answer=f"A {key}", at_s=at_s, kind="tactic")
    db.add(i); db.flush()
    c = ReviewCard(insight_id=i.id, due_at=due, interval_days=3, ease=2.4); db.add(c); db.flush()
    return c


def test_due_cards_carry_moment_and_schedule(authed, db_session):
    now = datetime.now(timezone.utc)
    _card(db_session, "m1", now - timedelta(hours=2), at_s=12.5, video="/v.mp4")
    _card(db_session, "m2", now + timedelta(days=4))
    body = authed.get("/api/review/today").json()
    c = next(c for c in body["cards"] if c["question"] == "Q m1?")
    assert c["at_s"] == 12.5 and c["has_video"] is True and c["insight_kind"] == "tactic"
    assert c["interval_days"] == 3 and c["ease"] == 2.4 and c["insight"] == "insight m1" and c["url"] == "https://x/u"
    assert body["daily_limit"] == 5 and body["reviewed_today"] >= 0
    assert body["next_due_at"] is not None  # m2, not in today's batch


def test_tags_counts(authed, db_session):
    db_session.add_all([
        Reel(source_key="t1", url="u", status="ready", tags=["persuasion", "pricing"]),
        Reel(source_key="t2", url="u", status="ready", tags=["persuasion"]),
        Reel(source_key="t3", url="u", status="failed", tags=["persuasion", "ghost"]),
    ])
    db_session.flush()
    rows = authed.get("/api/tags").json()
    counts = {r["tag"]: r["count"] for r in rows}
    assert counts["persuasion"] == 2 and counts["pricing"] == 1 and "ghost" not in counts
    assert rows.index({"tag": "persuasion", "count": 2}) < rows.index({"tag": "pricing", "count": 1})
