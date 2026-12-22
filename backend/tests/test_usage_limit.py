from datetime import datetime, timezone

from app.ai.base import classify, limit_resets_at
from app.ai.claude_cli import ClaudeError

NOW = datetime(2026, 12, 18, 6, 0, tzinfo=timezone.utc)


def test_claude_weekly_limit_is_a_usage_limit():
    e = ClaudeError("Claude error: You've hit your weekly limit · resets Dec 20 at 3:30pm (Asia/Calcutta)")
    assert e.kind == "rate_limited"
    assert classify("x", "You've hit your session limit · resets 9pm", login_hint="").kind == "rate_limited"


def test_reset_time_with_a_date_and_zone():
    at = limit_resets_at("You've hit your weekly limit · resets Dec 20 at 3:30pm (Asia/Calcutta)", NOW)
    assert at == datetime(2026, 12, 20, 10, 0, tzinfo=timezone.utc)


def test_reset_time_today_or_tomorrow():
    assert limit_resets_at("limit · resets 9pm (UTC)", NOW) == datetime(2026, 12, 18, 21, 0, tzinfo=timezone.utc)
    assert limit_resets_at("limit · resets 5am (UTC)", NOW) == datetime(2026, 12, 19, 5, 0, tzinfo=timezone.utc)


def test_reset_date_across_new_year():
    late = datetime(2026, 12, 30, 12, 0, tzinfo=timezone.utc)
    assert limit_resets_at("resets Jan 2 at 8am (UTC)", late) == datetime(2027, 1, 2, 8, 0, tzinfo=timezone.utc)


def test_no_reset_time():
    assert limit_resets_at("rate limit exceeded", NOW) is None
    assert limit_resets_at("resets at 99pm", NOW) is None


def test_a_save_that_hits_the_limit_resumes_when_it_lifts(db_session, tmp_path):
    from datetime import timedelta

    from sqlalchemy import select

    from app.models import Job, Reel
    from app.pipeline.steps import process_reel
    from tests.fakes import FakeAnalyzer, make_deps

    soon = datetime.now(timezone.utc) + timedelta(hours=5)
    msg = f"Claude error: You've hit your weekly limit · resets {soon.strftime('%b %-d at %-I:%M%p').lower()} (UTC)"
    r = Reel(kind="web", source_key="LIM", url="https://x/lim", status="queued", body_text="Some article text.")
    db_session.add(r); db_session.flush()
    deps = make_deps(tmp_path, analyzer=FakeAnalyzer(error=ClaudeError(msg)))
    process_reel(db_session, r.id, deps)
    assert (r.status, r.error_code) == ("failed", "rate_limited") and "continues by itself" in r.error
    job = db_session.scalar(select(Job).where(Job.reel_id == r.id, Job.status == "pending"))
    assert job is not None and timedelta(hours=4) < job.run_after - datetime.now(timezone.utc) < timedelta(hours=6)
