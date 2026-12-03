from datetime import datetime, timezone

from app.models import Reel


def _at(db, key, iso):
    r = Reel(source_key=key, url="u", status="ready", created_at=datetime.fromisoformat(iso)); db.add(r); db.flush()
    return r


def test_day_and_month_filters_use_local_timezone(authed, db_session, monkeypatch):
    from app.config import get_settings

    monkeypatch.setattr(get_settings(), "timezone", "Asia/Kolkata")
    # 1 Dec 02:00 IST == 30 Nov 20:30 UTC
    r = _at(db_session, "tz1", "2026-11-30T20:30:00+00:00")
    assert [i["id"] for i in authed.get("/api/reels?from=2026-12-01&to=2026-12-01").json()["items"]] == [r.id]
    assert authed.get("/api/reels?from=2026-11-01&to=2026-11-30").json()["total"] == 0
    months = authed.get("/api/timeline").json()
    assert months == [{"month": "2026-12", "count": 1}]


def test_local_timezone_detected():
    from app.config import local_timezone

    assert local_timezone()  # e.g. "Asia/Kolkata" on the owner's Mac; never empty
