from datetime import date

from app.models import Insight, Practice, Reel
from app.pipeline.understand import InsightOut, understand_step
from app.storage import Storage
from tests.fakes import FakeAnalyzer, analysis


def test_understanding_stores_tactic_and_try_it(db_session, tmp_path):
    r = Reel(source_key="P1", url="u"); db_session.add(r); db_session.flush()
    a = analysis(insights=[InsightOut(text="Open with the payoff", importance="core", question="q?", answer="a",
                                      kind="tactic", try_it="In your next reel, show the result in the first second.")])
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(a))
    i = r.insights[0]
    assert i.kind == "tactic" and i.try_it.startswith("In your next reel")


def _tactic(db):
    r = Reel(source_key="P2", url="u", status="ready", title="Hooks"); db.add(r); db.flush()
    i = Insight(reel_id=r.id, position=0, text="Open with the payoff", kind="tactic", try_it="Show the result first.")
    db.add(i); db.flush()
    return i


def test_plan_list_and_update_practice(authed, db_session):
    i = _tactic(db_session)
    r = authed.post("/api/practice", json={"insight_id": i.id})
    assert r.status_code == 201
    again = authed.post("/api/practice", json={"insight_id": i.id})
    assert again.status_code == 200  # already planned this week
    week = authed.get("/api/practice/week").json()
    assert len(week) == 1 and week[0]["try_it"] == "Show the result first." and week[0]["reel_title"] == "Hooks"
    pid = week[0]["id"]
    assert authed.post(f"/api/practice/{pid}", json={"status": "done"}).json()["status"] == "done"
    assert authed.get("/api/practice/week").json()[0]["status"] == "done"


def test_not_yet_rolls_to_next_week(authed, db_session):
    i = _tactic(db_session)
    pid = authed.post("/api/practice", json={"insight_id": i.id}).json()["id"]
    authed.post(f"/api/practice/{pid}", json={"status": "later"})
    p = db_session.get(Practice, pid)
    db_session.refresh(p)
    assert p.status == "planned" and p.week_start > date.today()


def test_detail_exposes_kind_and_practice(authed, db_session):
    i = _tactic(db_session)
    authed.post("/api/practice", json={"insight_id": i.id})
    ins = authed.get(f"/api/reels/{i.reel_id}").json()["insights"][0]
    assert ins["kind"] == "tactic" and ins["try_it"] and ins["practicing"] is True
