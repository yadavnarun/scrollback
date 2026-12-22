"""GET /api/today — everything the top of the Today screen needs, in one read-only call.

`scope` (all | personal | vault:<id>) limits the items shown; Recall and practice are always the user's own, and
the digest is the scope's vault (the personal vault for `all`)."""
from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import extract, func, select
from sqlalchemy.orm import Session, aliased, selectinload

from app.api.practice import practice_week
from app.api.schemas import card_options, reel_card
from app.auth import current_user, require_auth
from app.config import get_settings
from app.db import get_session
from app.models import Digest, Event, Insight, Reel, ReelLink, ReviewCard, User
from app.review import _local_midnight, daily_limit, due_today, streak
from app.vaults import Scope, personal_vault_id, resolve_scope, visible

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])

JUST_HOURS = 48
JUST_LIMIT = 8
PAST_LIMIT = 3
PAST_MIN_AGE_DAYS = 3        # young libraries still get something back after a few days
ON_THIS_DAY_MIN_AGE_DAYS = 14


def core_insight(r: Reel) -> str | None:
    """The item's first core point (falls back to its first point of any weight)."""
    ins = sorted(r.insights, key=lambda i: i.position)
    pick = next((i for i in ins if i.importance == "core"), ins[0] if ins else None)
    return pick.text if pick else None


def _with_insight(r: Reel, user_id: int) -> dict:
    return reel_card(r, user_id) | {"core_insight": core_insight(r)}


def _recall(session: Session, user_id: int) -> dict:
    due = len(due_today(session, user_id, daily_limit()))
    end_of_day = _local_midnight() + timedelta(days=1)
    mine = (ReviewCard.user_id == user_id, ReviewCard.suspended.is_(False))
    nxt = session.scalar(
        select(func.min(ReviewCard.due_at)).join(Insight).join(Reel)
        .where(*mine, ReviewCard.due_at > end_of_day, Reel.status == "ready", Insight.question.is_not(None),
               visible(resolve_scope(session, user_id))))
    total = session.scalar(select(func.count()).select_from(ReviewCard).where(*mine)) or 0
    return {"due": due, "next_due_at": nxt.isoformat() if nxt else None, "total": total, "streak": streak(session, user_id)}


def _just_understood(session: Session, sc: Scope) -> list[dict]:
    since = datetime.now(timezone.utc) - timedelta(hours=JUST_HOURS)
    rows = session.scalars(
        select(Reel).options(*card_options(), selectinload(Reel.insights)).where(Reel.status == "ready", Reel.processed_at >= since, visible(sc))
        .order_by(Reel.processed_at.desc(), Reel.id.desc()).limit(JUST_LIMIT)).all()
    return [_with_insight(r, sc.user_id) for r in rows]


def _connection(session: Session, sc: Scope) -> dict | None:
    a, b = aliased(Reel), aliased(Reel)
    row = session.execute(
        select(ReelLink, a, b).join(a, a.id == ReelLink.reel_id).join(b, b.id == ReelLink.other_id)
        .where(a.status == "ready", b.status == "ready", visible(sc, a.id), visible(sc, b.id))
        .order_by(ReelLink.created_at.desc(), ReelLink.id.desc()).limit(1)).first()
    if row is None:
        return None
    link, ra, rb = row
    return {"a": reel_card(ra, sc.user_id), "b": reel_card(rb, sc.user_id), "reason": link.reason,
            "created_at": link.created_at.isoformat() if link.created_at else None}


def _past(session: Session, sc: Scope) -> list[dict]:
    """Items saved on this calendar day in an earlier month or year first, then things you saved but never opened,
    then anything older — each a daily-stable random pick, so the section changes once a day, not on every refresh."""
    tz = get_settings().timezone
    local = func.timezone(tz, Reel.created_at)
    today_local = func.timezone(tz, func.now())
    daily = func.md5(func.concat(Reel.id, func.current_date()))
    older = (Reel.status == "ready", Reel.created_at < func.now() - timedelta(days=PAST_MIN_AGE_DAYS), visible(sc))
    on_day = session.scalars(
        select(Reel).options(*card_options(), selectinload(Reel.insights)).where(*older, Reel.created_at < func.now() - timedelta(days=ON_THIS_DAY_MIN_AGE_DAYS),
                           extract("day", local) == extract("day", today_local))
        .order_by(daily).limit(PAST_LIMIT)).all()
    picked = [_with_insight(r, sc.user_id) | {"on_this_day": True, "unopened": False} for r in on_day]
    seen = [r.id for r in on_day]
    if len(picked) < PAST_LIMIT:
        opened = select(Event.reel_id).where(Event.kind == "item_open", Event.user_id == sc.user_id,
                                             Event.reel_id.is_not(None))
        never = session.scalars(
            select(Reel).options(*card_options(), selectinload(Reel.insights)).where(*older, Reel.id.not_in(seen or [-1]), Reel.id.not_in(opened))
            .order_by(daily).limit(PAST_LIMIT - len(picked))).all()
        picked += [_with_insight(r, sc.user_id) | {"on_this_day": False, "unopened": True} for r in never]
        seen += [r.id for r in never]
    if len(picked) < PAST_LIMIT:
        rest = session.scalars(
            select(Reel).options(*card_options(), selectinload(Reel.insights)).where(*older, Reel.id.not_in(seen or [-1]))
            .order_by(daily).limit(PAST_LIMIT - len(picked))).all()
        picked += [_with_insight(r, sc.user_id) | {"on_this_day": False, "unopened": False} for r in rest]
    return picked


def _digest(session: Session, sc: Scope) -> dict | None:
    vid = sc.vault_id or personal_vault_id(session, sc.user_id)
    d = session.scalar(select(Digest).where(Digest.vault_id == vid).order_by(Digest.week_start.desc()).limit(1))
    if d is None:
        return None
    return {"id": d.id, "vault_id": d.vault_id, "week_start": d.week_start.isoformat(), "item_count": d.item_count,
            "created_at": d.created_at.isoformat()}


@router.get("/today")
def today(scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    sc = resolve_scope(session, user, scope)
    failed = session.scalar(select(func.count()).select_from(Reel).where(Reel.status == "failed", visible(sc))) or 0
    return {
        "scope": sc.name,
        "recall": _recall(session, user.id),
        "just_understood": _just_understood(session, sc),
        "connection": _connection(session, sc),
        "past": _past(session, sc),
        "practice": practice_week(session, user.id),
        "digest": _digest(session, sc),
        "failed": failed,
    }
