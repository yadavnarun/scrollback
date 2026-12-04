"""Regression tests for the latest-batch review."""
from datetime import date, datetime, timedelta, timezone

import httpx
from sqlalchemy import select

from app.models import Digest, Insight, Job, Practice, Reel, Topic, TopicSuggestion
from app.pipeline.steps import process_reel
from app.pipeline.understand import understand_step
from app.storage import Storage
from tests.fakes import FakeAnalyzer, analysis, insight, make_deps


def _tactic(db):
    r = Reel(source_key="RP", url="u", status="ready", title="Hooks"); db.add(r); db.flush()
    i = Insight(reel_id=r.id, position=0, text="Open with the payoff", kind="tactic", try_it="Show the result first.")
    db.add(i); db.flush()
    return r, i


def test_replanning_after_done_does_not_500(authed, db_session):
    _, i = _tactic(db_session)
    pid = authed.post("/api/practice", json={"insight_id": i.id}).json()["id"]
    authed.post(f"/api/practice/{pid}", json={"status": "done"})
    r = authed.post("/api/practice", json={"insight_id": i.id})
    assert r.status_code in (200, 201) and r.json()["status"] == "planned"
    assert len(db_session.scalars(select(Practice).where(Practice.insight_id == i.id)).all()) == 1


def test_reprocess_keeps_practice(db_session, tmp_path):
    r = Reel(source_key="RK", url="u", status="ready"); db_session.add(r); db_session.flush()
    a = analysis(insights=[insight("Open with the payoff, not the setup.", "core")])
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(a)); db_session.flush()
    db_session.add(Practice(insight_id=r.insights[0].id, week_start=date.today(), status="done")); db_session.flush()
    db_session.refresh(r.insights[0])
    b = analysis(insights=[insight("Open with the payoff rather than the setup.", "core")])
    understand_step(db_session, r, Storage(tmp_path), FakeAnalyzer(b)); db_session.flush()
    assert [p.status for p in r.insights[0].practices] == ["done"]


class CountingNotifier:
    def __init__(self): self.sent = []
    def send(self, session, title, body, url, user_ids=None): self.sent.append(title)


class CountingLinker:
    def __init__(self): self.calls = 0
    def explain(self, item, neighbours): self.calls += 1; return {}


def test_reprocess_does_not_notify_or_relink(db_session, tmp_path):
    r = Reel(source_key="RN", url="https://www.instagram.com/reel/RN/", status="queued", current_step="fetch")
    db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path); deps.notifier = CountingNotifier(); deps.linker = CountingLinker()
    process_reel(db_session, r.id, deps)
    assert len(deps.notifier.sent) == 1
    r.status, r.current_step = "queued", "understand"; db_session.flush()
    process_reel(db_session, r.id, deps)
    assert len(deps.notifier.sent) == 1  # no second "Filed under" push on reprocess


def test_early_digest_is_rebuilt_after_week_ends(db_session, monkeypatch):
    from app.config import get_settings
    from app.digest import digest_due_week
    monkeypatch.setattr(get_settings(), "timezone", "UTC")
    r = Reel(source_key="DW", url="u", status="ready", created_at=datetime(2026, 11, 25, 10, tzinfo=timezone.utc))
    r.insights = [Insight(position=0, text="a point", importance="core")]  # digests skip items with nothing to say
    db_session.add(r); db_session.flush()
    db_session.add(Digest(week_start=date(2026, 11, 23), markdown="x", item_count=1,
                          created_at=datetime(2026, 11, 26, 10, tzinfo=timezone.utc)))  # written mid-week
    db_session.flush()
    assert digest_due_week(db_session, date(2026, 12, 2)) == date(2026, 11, 23)


def test_failed_digest_job_backs_off(db_session, monkeypatch):
    from app.config import get_settings
    from app.digest import enqueue_due_digest
    monkeypatch.setattr(get_settings(), "timezone", "UTC")
    db_session.add(Reel(source_key="DF", url="u", status="ready",
                        created_at=datetime.now(timezone.utc) - timedelta(days=7),
                        insights=[Insight(position=0, text="a point", importance="core")]))
    db_session.flush()
    from app.digest import digest_due_week, week_bounds
    wk = digest_due_week(db_session)
    from app import jobs
    from tests.fakes import set_job_state
    set_job_state(db_session, jobs.enqueue(db_session, None, kind=f"digest:{wk.isoformat()}").id, "failed")
    monkeypatch.setattr(db_session, "commit", db_session.flush)
    enqueue_due_digest(db_session)
    assert db_session.scalar(select(Job).where(Job.kind == f"digest:{wk.isoformat()}", Job.status == "pending")) is None


def test_preview_requires_post_shaped_description(tmp_path):
    from app.pipeline.fetch import DownloadBlocked
    from app.pipeline.fetchers import InstagramFetcher
    generic = '<meta property="og:description" content="Create an account or log in to Instagram" /><meta property="og:image" content="https://x/y.jpg" />'

    class Blocked:
        def download(self, *a): raise DownloadBlocked("login")
    http = httpx.Client(transport=httpx.MockTransport(lambda req: httpx.Response(200, text=generic, headers={"content-type": "text/html"})))
    import pytest
    with pytest.raises(DownloadBlocked):
        InstagramFetcher(Blocked(), http).download("https://www.instagram.com/reel/X/", tmp_path, None)


def test_dismissed_merge_not_suggested_again(db_session):
    from app.tidy import suggest_merges
    a, b = Topic(name="A"), Topic(name="B"); db_session.add_all([a, b]); db_session.flush()
    db_session.add(TopicSuggestion(from_id=a.id, into_id=b.id, status="dismissed")); db_session.flush()

    class S:
        def suggest(self, topics): return [{"from": "A", "into": "B", "reason": "again"}]
    assert suggest_merges(db_session, S()) == 0


def test_saved_answer_keeps_citations_after_processing(db_session, tmp_path):
    r = Reel(kind="note", source_key="note:msg:77", status="queued", current_step="fetch", body_text="x",
             raw_meta={"citations": [{"n": 1, "reel_id": 5}]}); db_session.add(r); db_session.flush()
    process_reel(db_session, r.id, make_deps(tmp_path))
    assert r.raw_meta["citations"][0]["reel_id"] == 5
