"""GET /api/today — everything the top of the Today screen needs, in one read-only call."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session, aliased

from app.api.practice import week as practice_week
from app.api.schemas import reel_card
from app.auth import require_auth
from app.config import get_settings
from app.db import get_session
from app.models import Digest, Insight, Reel, ReelLink, ReviewCard
from app.review import _local_midnight, daily_limit, due_today

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])

JUST_HOURS = 48
JUST_LIMIT = 8
PAST_LIMIT = 3
PAST_MIN_AGE_DAYS = 14


def core_insight(r: Reel) -> str | None:
    """The item's first core point (falls back to its first point of any weight)."""
    ins = sorted(r.insights, key=lambda i: i.position)
    pick = next((i for i in ins if i.importance == "core"), ins[0] if ins else None)
    return pick.text if pick else None


def _with_insight(r: Reel) -> dict:
    return reel_card(r) | {"core_insight": core_insight(r)}


def _recall(session: Session) -> dict:
    due = len(due_today(session, daily_limit()))
    end_of_day = _local_midnight() + timedelta(days=1)
    nxt = session.scalar(
        select(func.min(ReviewCard.due_at)).join(Insight).join(Reel)
        .where(ReviewCard.suspended.is_(False), ReviewCard.due_at > end_of_day, Reel.status == "ready",
               Insight.question.is_not(None)))
    total = session.scalar(
        select(func.count()).select_from(ReviewCard).where(ReviewCard.suspended.is_(False))) or 0
    return {"due": due, "next_due_at": nxt.isoformat() if nxt else None, "total": total}


def _just_understood(session: Session) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(hours=JUST_HOURS)
    rows = session.scalars(
        select(Reel).where(Reel.status == "ready", Reel.processed_at >= since)
        .order_by(Reel.processed_at.desc(), Reel.id.desc()).limit(JUST_LIMIT)).all()
    return [_with_insight(r) for r in rows]


def _connection(session: Session) -> dict | None:
    a, b = aliased(Reel), aliased(Reel)
    row = session.execute(
        select(ReelLink, a, b).join(a, a.id == ReelLink.reel_id).join(b, b.id == ReelLink.other_id)
        .where(a.status == "ready", b.status == "ready")
        .order_by(ReelLink.created_at.desc(), ReelLink.id.desc()).limit(1)).first()
    if row is None:
        return None
    link, ra, rb = row
    return {"a": reel_card(ra), "b": reel_card(rb), "reason": link.reason,
            "created_at": link.created_at.isoformat() if link.created_at else None}


def _past(session: Session) -> list[dict]:
    """Items saved on this calendar day in an earlier month or year first, then a daily-stable random pick."""
    tz = get_settings().timezone
    local = func.timezone(tz, Reel.created_at)
    today_local = func.timezone(tz, func.now())
    older = (Reel.status == "ready", Reel.created_at < func.now() - timedelta(days=PAST_MIN_AGE_DAYS))
    on_day = session.scalars(
        select(Reel).where(*older, extract("day", local) == extract("day", today_local))
        .order_by(func.md5(func.concat(Reel.id, func.current_date()))).limit(PAST_LIMIT)).all()
    picked = [_with_insight(r) | {"on_this_day": True} for r in on_day]
    if len(picked) < PAST_LIMIT:
        seen = [r.id for r in on_day] or [-1]
        rest = session.scalars(
            select(Reel).where(*older, Reel.id.not_in(seen))
            .order_by(func.md5(func.concat(Reel.id, func.current_date()))).limit(PAST_LIMIT - len(picked))).all()
        picked += [_with_insight(r) | {"on_this_day": False} for r in rest]
    return picked


def _digest(session: Session) -> dict | None:
    d = session.scalar(select(Digest).order_by(Digest.week_start.desc()).limit(1))
    if d is None:
        return None
    return {"id": d.id, "week_start": d.week_start.isoformat(), "item_count": d.item_count,
            "created_at": d.created_at.isoformat()}


@router.get("/today")
def today(session: Session = Depends(get_session)):
    failed = session.scalar(select(func.count()).select_from(Reel).where(Reel.status == "failed")) or 0
    return {
        "recall": _recall(session),
        "just_understood": _just_understood(session),
        "connection": _connection(session),
        "past": _past(session),
        "practice": practice_week(session=session),
        "digest": _digest(session),
        "failed": failed,
    }
