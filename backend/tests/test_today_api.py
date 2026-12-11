from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from app.config import get_settings
from app.models import Digest, Insight, Practice, Reel, ReelLink, ReviewCard


def _reel(db, key, *, status="ready", title=None, processed_h=None, created=None, insights=()):
    now = datetime.now(timezone.utc)
    r = Reel(source_key=key, url="u", status=status, title=title or key,
             processed_at=now - timedelta(hours=processed_h) if processed_h is not None else None)
    if created is not None:
        r.created_at = created
    db.add(r); db.flush()
    for pos, (text, imp) in enumerate(insights):
        db.add(Insight(reel_id=r.id, position=pos, text=text, importance=imp, question=f"q {text}?", answer="a"))
    db.flush()
    db.refresh(r)
    return r


def test_today_empty_library(authed):
    body = authed.get("/api/today").json()
    assert body["recall"]["due"] == 0 and body["recall"]["next_due_at"] is None
    assert body["just_understood"] == [] and body["past"] == [] and body["connection"] is None
    assert body["practice"] == [] and body["digest"] is None and body["failed"] == 0


def test_just_understood_has_core_insight_and_skips_old_or_unfinished(authed, db_session):
    fresh = _reel(db_session, "J1", processed_h=2, insights=[("a detail", "supporting"), ("the big idea", "core")])
    _reel(db_session, "J2", processed_h=80, insights=[("too old", "core")])
    _reel(db_session, "J3", status="processing", processed_h=1)
    body = authed.get("/api/today").json()
    assert [c["id"] for c in body["just_understood"]] == [fresh.id]
    assert body["just_understood"][0]["core_insight"] == "the big idea"


def test_connection_is_latest_link_between_ready_items(authed, db_session):
    a, b = _reel(db_session, "L1"), _reel(db_session, "L2")
    c = _reel(db_session, "L3", status="processing")
    db_session.add(ReelLink(reel_id=a.id, other_id=b.id, reason="same bias, different angle", score=0.9)); db_session.flush()
    db_session.add(ReelLink(reel_id=c.id, other_id=a.id, reason="not ready yet", score=0.9)); db_session.flush()
    conn = authed.get("/api/today").json()["connection"]
    assert conn["a"]["id"] == a.id and conn["b"]["id"] == b.id and conn["reason"] == "same bias, different angle"


def test_past_prefers_on_this_day_and_caps_at_three(authed, db_session):
    tz = ZoneInfo(get_settings().timezone)
    year_ago = datetime.now(tz).replace(year=datetime.now(tz).year - 1, hour=12)
    on_day = _reel(db_session, "P0", created=year_ago, insights=[("remember this", "core")])
    for n in range(4):
        _reel(db_session, f"P{n + 1}", created=datetime.now(timezone.utc) - timedelta(days=40 + n))
    _reel(db_session, "Pnew", created=datetime.now(timezone.utc) - timedelta(days=2))
    past = authed.get("/api/today").json()["past"]
    assert len(past) == 3
    assert past[0]["id"] == on_day.id and past[0]["on_this_day"] is True and past[0]["core_insight"] == "remember this"
    assert all(p["source_key"] != "Pnew" for p in past)
    assert len({p["id"] for p in past}) == 3


def test_recall_due_and_next_due(authed, db_session):
    r = _reel(db_session, "R1", insights=[("due now", "core"), ("due later", "core")])
    now = datetime.now(timezone.utc)
    db_session.add(ReviewCard(insight_id=r.insights[0].id, due_at=now - timedelta(hours=1)))
    later = now + timedelta(days=4)
    db_session.add(ReviewCard(insight_id=r.insights[1].id, due_at=later))
    db_session.flush()
    rec = authed.get("/api/today").json()["recall"]
    assert rec["due"] == 1 and rec["total"] == 2
    assert datetime.fromisoformat(rec["next_due_at"]) == later


def test_practice_digest_and_failed_are_included(authed, db_session):
    from app.api.practice import this_week

    r = _reel(db_session, "T1")
    i = Insight(reel_id=r.id, position=0, text="Open with the payoff", kind="tactic", try_it="Show the result first.")
    db_session.add(i); db_session.flush()
    db_session.add(Practice(insight_id=i.id, week_start=this_week()))
    db_session.add(Digest(week_start=this_week(), markdown="# week", item_count=7))
    _reel(db_session, "F1", status="failed")
    db_session.flush()
    body = authed.get("/api/today").json()
    assert body["practice"][0]["try_it"] == "Show the result first." and body["practice"][0]["status"] == "planned"
    assert body["digest"]["item_count"] == 7
    assert body["failed"] == 1


def test_past_surfaces_never_opened_items_from_a_young_library(authed, db_session):
    """A two-week-old library still gets something back, and what you never opened comes first."""
    from app.models import Event
    from app.vaults import instance_owner_id

    opened = [_reel(db_session, f"O{n}", created=datetime.now(timezone.utc) - timedelta(days=5)) for n in range(3)]
    never = _reel(db_session, "N0", created=datetime.now(timezone.utc) - timedelta(days=4))
    _reel(db_session, "Ntoo_new", created=datetime.now(timezone.utc) - timedelta(days=1))
    uid = instance_owner_id(db_session)
    for r in opened:
        db_session.add(Event(kind="item_open", reel_id=r.id, user_id=uid))
    db_session.flush()
    past = authed.get("/api/today").json()["past"]
    assert past[0]["id"] == never.id and past[0]["unopened"] is True
    assert {p["id"] for p in past[1:]} <= {r.id for r in opened} and len(past) == 3
    assert all(p["unopened"] is False for p in past[1:])
