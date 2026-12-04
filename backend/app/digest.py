"""Weekly digest: a vault's saves of the week boiled down to a few big ideas, with citations — one per vault (the
personal vault's is what the app wrote before vaults existed). A save counts in the week it was added to the vault."""
import logging
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import jobs
from app.ask import Source
from app.config import get_settings
from app.models import Digest, Job, Reel, Vault, VaultItem

log = logging.getLogger("reel.digest")
MAX_ITEMS = 40


def week_bounds(day: date, first_weekday: int = 0) -> tuple[date, date]:
    """The 7-day week containing `day`, starting on `first_weekday` (0 = Monday)."""
    start = day - timedelta(days=(day.weekday() - first_weekday) % 7)
    return start, start + timedelta(days=6)


def digest_kind(week_start: date, vault_id: int) -> str:
    return f"digest:{week_start.isoformat()}@{vault_id}"


def _default_vault(session: Session, vault_id: int | None) -> int:
    if vault_id is not None:
        return vault_id
    from app.vaults import instance_owner_id, personal_vault_id

    return personal_vault_id(session, instance_owner_id(session))


def _week_items(session: Session, week_start: date, vault_id: int | None = None) -> list[Reel]:
    vault_id = _default_vault(session, vault_id)
    tz = ZoneInfo(get_settings().timezone)
    lo = datetime.combine(week_start, time.min, tzinfo=tz)
    hi = lo + timedelta(days=7)
    return list(session.scalars(select(Reel).join(VaultItem, VaultItem.reel_id == Reel.id)
                                .where(VaultItem.vault_id == vault_id, Reel.status == "ready",
                                       VaultItem.added_at >= lo, VaultItem.added_at < hi, has_substance())
                                .order_by(VaultItem.added_at, Reel.id).limit(MAX_ITEMS)))


def has_substance():
    """SQL condition: the item has at least one non-trivia key point. Items with nothing worth saying (a blank
    screenshot, an unreadable upload) are left out of digests and topic syntheses."""
    from sqlalchemy import exists

    from app.models import Insight

    return exists().where(Insight.reel_id == Reel.id, Insight.importance != "trivia")


def build_digest(session: Session, week_start: date, synthesizer, vault_id: int | None = None) -> Digest | None:
    vault_id = _default_vault(session, vault_id)
    items = _week_items(session, week_start, vault_id)
    if not items:
        log.info("digest for week of %s in vault %s skipped: no items with key points", week_start, vault_id)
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
    from app.synthesis import _accepts_vault

    vault = session.get(Vault, vault_id)
    extra = {}
    if vault is not None and vault.kind == "shared" and (vault.context or "").strip() and _accepts_vault(synthesizer):
        extra = {"vault": {"name": vault.name, "context": vault.context.strip()}}
    md = synthesizer.synthesize(label, sources, **extra)
    d = session.scalar(select(Digest).where(Digest.week_start == week_start, Digest.vault_id == vault_id)) \
        or Digest(week_start=week_start, vault_id=vault_id)
    d.markdown, d.item_count = md, len(items)
    d.created_at = datetime.now(timezone.utc)  # when this version was written ("Run now" rebuilds in place)
    d.citations = [{"n": s.n, "reel_id": s.reel_id, "title": s.title, "creator_handle": s.creator_handle,
                    "thumb_url": s.thumb_url, "kind": s.kind} for s in sources]
    session.add(d)
    session.flush()
    return d


def digest_due_week(session: Session, today: date | None = None, vault_id: int | None = None) -> date | None:
    """Last week's start date if the vault has saves from it but no (complete) digest yet."""
    vault_id = _default_vault(session, vault_id)
    today = today or datetime.now(ZoneInfo(get_settings().timezone)).date()
    cfg = get_settings().digest
    if not cfg.enabled:
        return None
    last_start = week_bounds(today, cfg.weekday_index)[0] - timedelta(days=7)
    week_end = datetime.combine(last_start + timedelta(days=7), time.min, tzinfo=ZoneInfo(get_settings().timezone))
    existing = session.scalar(select(Digest).where(Digest.week_start == last_start, Digest.vault_id == vault_id))
    if existing and existing.created_at >= week_end:
        return None  # a complete digest exists; one written mid-week gets rebuilt
    return last_start if _week_items(session, last_start, vault_id) else None


def enqueue_due_digest(session: Session) -> None:
    """Queue last week's digest for every vault that has one due (personal vaults and shared ones)."""
    queued = False
    for vault_id in session.scalars(select(Vault.id).order_by(Vault.id)).all():
        week = digest_due_week(session, vault_id=vault_id)
        if not week:
            continue
        kind = digest_kind(week, vault_id)
        recent_failure = session.scalar(select(Job.id).where(Job.kind == kind, Job.status == "failed",
                                                             Job.created_at > datetime.now(timezone.utc) - timedelta(hours=24)))
        if recent_failure:
            continue  # back off for a day instead of retrying every hour
        jobs.enqueue(session, None, kind=kind)
        queued = True
    if queued:
        session.commit()
