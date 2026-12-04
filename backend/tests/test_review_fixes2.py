"""Regression tests for the UX-overhaul review findings."""
from datetime import datetime, timedelta, timezone

from sqlalchemy import select

from app import jobs
from app.models import Insight, Job, Reel, ReviewCard
from app.pipeline.understand import understand_step
from app.review import due_today, schedule
from app.storage import Storage
from tests.fakes import FakeAnalyzer, analysis, insight

NOW = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)


def test_reprocess_keeps_review_history_and_stars(db_session, tmp_path, owner_id):
    r = Reel(source_key="RH", url="u", status="ready"); db_session.add(r); db_session.flush()
    a = analysis(insights=[insight("Losses hurt 2x", "core"), insight("Detail B", "supporting")])
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(a)); db_session.flush()
    core = r.insights[0].cards[0]
    schedule(core, "good", NOW); schedule(core, "good", NOW)
    starred = r.insights[1]
    from app.review import ensure_card
    ensure_card(starred, owner_id); db_session.flush()
    # reprocess with the same insight texts (a new model run)
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(a)); db_session.flush()
    by_text = {i.text: i for i in r.insights}
    assert by_text["Losses hurt 2x"].cards[0].reps == 2
    assert by_text["Detail B"].cards and not by_text["Detail B"].cards[0].suspended


def _card(db, text, due, last=None):
    r = Reel(source_key=f"c:{text}", url="u", status="ready"); db.add(r); db.flush()
    i = Insight(reel_id=r.id, position=0, text=text, importance="core", question="q?", answer="a"); db.add(i); db.flush()
    c = ReviewCard(insight_id=i.id, due_at=due, last_reviewed_at=last); db.add(c); db.flush()
    return c


def test_daily_limit_counts_cards_already_reviewed_today(db_session):
    from app.review import _local_midnight
    now = datetime.now(timezone.utc)
    reviewed_at = max(_local_midnight() + timedelta(seconds=1), now - timedelta(minutes=5))  # "today" even just after midnight
    for n in range(3):
        _card(db_session, f"done{n}", now + timedelta(days=3), last=reviewed_at)
    for n in range(6):
        _card(db_session, f"due{n}", now - timedelta(days=1))
    from app.vaults import instance_owner_id
    assert len(due_today(db_session, instance_owner_id(db_session), 5)) == 2


def test_fuzzy_never_later_than_good_for_new_card():
    from app.models import ReviewCard as RC
    f = schedule(RC(interval_days=0, ease=2.5, reps=0, lapses=0), "fuzzy", NOW)
    g = schedule(RC(interval_days=0, ease=2.5, reps=0, lapses=0), "good", NOW)
    assert f.interval_days <= g.interval_days


def test_manual_retry_runs_now_during_auto_retry_wait(db_session):
    from app.pipeline.steps import retry_reel

    r = Reel(source_key="AR", url="u", status="failed", error_code="rate_limited", current_step="fetch",
             features={"auto_retries": 3}); db_session.add(r); db_session.flush()
    j = jobs.enqueue(db_session, r.id, run_after=datetime.now(timezone.utc) + timedelta(minutes=40))
    assert j.run_after > datetime.now(timezone.utc)
    retry_reel(db_session, r.id)
    db_session.refresh(j)
    assert j.run_after <= datetime.now(timezone.utc)
    assert r.error_code is None and r.features["auto_retries"] == 0


def test_reprocess_keeps_history_when_wording_changes(db_session, tmp_path):
    r = Reel(source_key="RW", url="u", status="ready"); db_session.add(r); db_session.flush()
    first = analysis(insights=[insight("Losses feel about twice as strong as equal gains.", "core"),
                               insight("Shopkeepers use 'offer ends tonight' urgency.", "core")])
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(first)); db_session.flush()
    schedule(r.insights[0].cards[0], "good", NOW); schedule(r.insights[0].cards[0], "good", NOW)
    second = analysis(insights=[insight("Shop owners exploit urgency like 'offer ends tonight'.", "core"),
                                insight("Losses feel roughly twice as strong as equivalent gains.", "core"),
                                insight("A brand new idea about anchoring prices.", "core")])
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(second)); db_session.flush()
    by_text = {i.text: (i.cards[0] if i.cards else None) for i in r.insights}
    assert by_text["Losses feel roughly twice as strong as equivalent gains."].reps == 2
    assert by_text["Shop owners exploit urgency like 'offer ends tonight'."].reps == 0
    assert by_text["A brand new idea about anchoring prices."].reps == 0
