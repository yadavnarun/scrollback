"""Weekly digest: the week's saves boiled down to a few big ideas, with citations."""
import logging
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import jobs
from app.ask import Source
from app.config import get_settings
from app.models import Digest, Job, Reel

log = logging.getLogger("reel.digest")
MAX_ITEMS = 40


def week_bounds(day: date, first_weekday: int = 0) -> tuple[date, date]:
    """The 7-day week containing `day`, starting on `first_weekday` (0 = Monday)."""
    start = day - timedelta(days=(day.weekday() - first_weekday) % 7)
    return start, start + timedelta(days=6)


def _week_items(session: Session, week_start: date) -> list[Reel]:
    tz = ZoneInfo(get_settings().timezone)
    lo = datetime.combine(week_start, time.min, tzinfo=tz)
    hi = lo + timedelta(days=7)
    return list(session.scalars(select(Reel).where(Reel.status == "ready", Reel.created_at >= lo, Reel.created_at < hi,
                                                   has_substance())
                                .order_by(Reel.created_at).limit(MAX_ITEMS)))


def has_substance():
    """SQL condition: the item has at least one non-trivia key point. Items with nothing worth saying (a blank
    screenshot, an unreadable upload) are left out of digests and topic syntheses."""
    from sqlalchemy import exists

    from app.models import Insight

    return exists().where(Insight.reel_id == Reel.id, Insight.importance != "trivia")


def build_digest(session: Session, week_start: date, synthesizer) -> Digest | None:
    items = _week_items(session, week_start)
    if not items:
        log.info("digest for week of %s skipped: no items with key points", week_start)
        return None
    sources = []
    for n, r in enumerate(items, 1):
        pts = "\n".join(f"- {i.text}" for i in r.insights if i.importance == "core") or (r.summary or "")
        sources.append(Source(n=n, reel_id=r.id, title=r.title or r.source_title or "Untitled",
                              creator_handle=r.creator.handle if r.creator else None,
                              text=f"Title: {r.title or ''}\nSummary: {r.summary or ''}\nKey points:\n{pts}"[:1500],
                              thumb_url=f"/media/{r.id}/thumb" if r.thumb_path else None, kind=r.kind))
    end = week_start + timedelta(days=6)
    label = f"Everything saved in the week of {week_start.day} {week_start:%b} – {end.day} {end:%b %Y} ({len(items)} items)"
    md = synthesizer.synthesize(label, sources)
    d = session.scalar(select(Digest).where(Digest.week_start == week_start)) or Digest(week_start=week_start)
    d.markdown, d.item_count = md, len(items)
    d.created_at = datetime.now(timezone.utc)  # when this version was written ("Run now" rebuilds in place)
    d.citations = [{"n": s.n, "reel_id": s.reel_id, "title": s.title, "creator_handle": s.creator_handle,
                    "thumb_url": s.thumb_url, "kind": s.kind} for s in sources]
    session.add(d)
    session.flush()
    return d


def digest_due_week(session: Session, today: date | None = None) -> date | None:
    """Last week's start date if it has saves but no digest yet."""
    today = today or datetime.now(ZoneInfo(get_settings().timezone)).date()
    cfg = get_settings().digest
    if not cfg.enabled:
        return None
    last_start = week_bounds(today, cfg.weekday_index)[0] - timedelta(days=7)
    week_end = datetime.combine(last_start + timedelta(days=7), time.min, tzinfo=ZoneInfo(get_settings().timezone))
    existing = session.scalar(select(Digest).where(Digest.week_start == last_start))
    if existing and existing.created_at >= week_end:
        return None  # a complete digest exists; one written mid-week gets rebuilt
    return last_start if _week_items(session, last_start) else None


def enqueue_due_digest(session: Session) -> None:
    week = digest_due_week(session)
    if not week:
        return
    kind = f"digest:{week.isoformat()}"
    recent_failure = session.scalar(select(Job.id).where(Job.kind == kind, Job.status == "failed",
                                                         Job.created_at > datetime.now(timezone.utc) - timedelta(hours=24)))
    if recent_failure:
        return  # back off for a day instead of retrying every hour
    jobs.enqueue(session, None, kind=kind)
    session.commit()
