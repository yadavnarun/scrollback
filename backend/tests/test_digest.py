from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select

from app.digest import build_digest, digest_due_week, week_bounds
from app.models import Digest, Insight, Job, Reel


class FakeSynth:
    def __init__(self): self.calls = []

    def synthesize(self, topic, sources):
        self.calls.append((topic, sources))
        return "- Big idea [1]"


def _item(db, key, when):
    r = Reel(source_key=key, url="u", status="ready", title=key, summary="s", created_at=when)
    r.insights = [Insight(position=0, text=f"{key} insight", importance="core")]
    db.add(r); db.flush()
    return r


def test_week_bounds_monday_start():
    assert week_bounds(date(2026, 12, 2)) == (date(2026, 11, 30), date(2026, 12, 6))


def test_build_digest_for_week(db_session, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "timezone", "UTC")
    _item(db_session, "in1", datetime(2026, 11, 24, 10, tzinfo=timezone.utc))
    _item(db_session, "in2", datetime(2026, 11, 29, 22, tzinfo=timezone.utc))
    _item(db_session, "out", datetime(2026, 12, 1, 9, tzinfo=timezone.utc))
    fs = FakeSynth()
    d = build_digest(db_session, date(2026, 11, 24), fs)
    assert d.item_count == 2 and d.markdown == "- Big idea [1]" and len(d.citations) == 2
    assert "24" in fs.calls[0][0] and "30 Nov" in fs.calls[0][0]
    # rebuilding replaces, not duplicates
    build_digest(db_session, date(2026, 11, 24), fs)
    assert len(db_session.scalars(select(Digest)).all()) == 1


def test_digest_due_for_last_week(db_session, monkeypatch):
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "timezone", "UTC")
    today = date(2026, 12, 2)
    assert digest_due_week(db_session, today) is None  # nothing saved last week
    _item(db_session, "lw", datetime(2026, 11, 25, 10, tzinfo=timezone.utc))
    assert digest_due_week(db_session, today) == date(2026, 11, 23)
    db_session.add(Digest(week_start=date(2026, 11, 23), markdown="x", citations=[], item_count=1)); db_session.flush()
    assert digest_due_week(db_session, today) is None


def test_digest_api(authed, db_session):
    db_session.add(Digest(week_start=date(2026, 11, 23), markdown="- idea [1]", citations=[{"n": 1, "reel_id": 1, "title": "T"}], item_count=4))
    db_session.flush()
    latest = authed.get("/api/digests").json()
    assert latest[0]["week_start"] == "2026-11-23" and latest[0]["item_count"] == 4 and latest[0]["markdown"] == "- idea [1]"
    assert authed.post("/api/digests/run").status_code == 202
    assert db_session.scalar(select(Job).where(Job.kind.like("digest:%"))) is not None
