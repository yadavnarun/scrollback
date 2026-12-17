"""The Recall streak (app.review.streak): consecutive days with a Recall answer, in the owner's timezone."""
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from app.models import Event
from app.review import streak

TZ = ZoneInfo("Asia/Kolkata")
NOW = datetime(2026, 12, 17, 9, 30, tzinfo=TZ)


def _answers(db_session, user_id, *days_ago, hour=8, kind="recall_grade"):
    for d in days_ago:
        db_session.add(Event(user_id=user_id, kind=kind, data={"grade": "good"},
                             created_at=(NOW - timedelta(days=d)).replace(hour=hour)))
    db_session.flush()


def test_no_answers_no_streak(db_session, owner_id):
    assert streak(db_session, owner_id, NOW) == {"days": 0, "today": False}


def test_counts_today_and_the_days_before(db_session, owner_id):
    _answers(db_session, owner_id, 0, 1, 2, 4)  # a gap 3 days ago ends it
    assert streak(db_session, owner_id, NOW) == {"days": 3, "today": True}


def test_alive_until_a_whole_day_is_missed(db_session, owner_id):
    _answers(db_session, owner_id, 1, 2)
    assert streak(db_session, owner_id, NOW) == {"days": 2, "today": False}
    assert streak(db_session, owner_id, NOW + timedelta(days=1)) == {"days": 0, "today": False}


def test_days_are_local_not_utc(db_session, owner_id):
    # 00:30 in India is still the previous day in UTC; it counts for the local day
    _answers(db_session, owner_id, 0, hour=0)
    _answers(db_session, owner_id, 1, hour=23)
    assert streak(db_session, owner_id, NOW) == {"days": 2, "today": True}


def test_only_recall_answers_count(db_session, owner_id):
    _answers(db_session, owner_id, 0, kind="recall_on")
    assert streak(db_session, owner_id, NOW)["days"] == 0


def test_a_resent_grade_is_not_a_second_review(authed, db_session, owner_id):
    """The app re-sends a grade it isn't sure landed (with when it was answered on the device); the same answer time is
    a duplicate however much later it arrives, and whatever the device's clock says, while a new answer counts."""
    from datetime import timezone

    from app.models import Insight, Reel, ReviewCard

    r = Reel(kind="web", source_key="https://example.org/a", url="https://example.org/a", title="A", status="ready")
    ins = Insight(position=0, text="Point", importance="core", kind="fact", question="Q?", answer="A.")
    r.insights.append(ins)
    db_session.add(r)
    db_session.flush()
    card = ReviewCard(user_id=owner_id, insight_id=ins.id, due_at=datetime.now(timezone.utc) - timedelta(hours=1))
    db_session.add(card)
    db_session.flush()
    answered = datetime.now(timezone.utc) + timedelta(minutes=10)  # a device clock running 10 minutes fast
    first = authed.post(f"/api/review/{card.id}", json={"grade": "good", "at": answered.isoformat()}).json()
    assert first["duplicate"] is False

    def later(minutes):  # as if the last review landed that long ago, past the double-tap guard
        card.last_reviewed_at = datetime.now(timezone.utc) - timedelta(minutes=minutes)
        db_session.flush()

    later(5)
    again = authed.post(f"/api/review/{card.id}", json={"grade": "good", "at": answered.isoformat()}).json()
    assert again["duplicate"] is True
    db_session.refresh(card)
    assert card.reps == 1
    later(5)
    behind = datetime.now(timezone.utc) - timedelta(minutes=30)  # a new answer from a device running 30 minutes slow
    assert authed.post(f"/api/review/{card.id}", json={"grade": "good", "at": behind.isoformat()}).json()["duplicate"] is False
    db_session.refresh(card)
    assert card.reps == 2
