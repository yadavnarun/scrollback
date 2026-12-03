from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.schemas import reel_card
from app.auth import require_auth
from app.config import get_settings
from app.db import get_session
from app.models import Creator, Reel

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


@router.get("/creators")
def creators(session: Session = Depends(get_session)):
    rows = session.execute(
        select(Creator, func.count(Reel.id)).join(Reel, Reel.creator_id == Creator.id)
        .group_by(Creator.id).order_by(func.count(Reel.id).desc(), Creator.handle)).all()
    return [{"id": c.id, "handle": c.handle, "name": c.display_name, "platform": c.platform, "url": c.profile_url,
             "followed": c.followed, "count": n} for c, n in rows]


@router.get("/sources")
def sources(session: Session = Depends(get_session)):
    rows = session.execute(select(Reel.kind, func.count()).group_by(Reel.kind).order_by(func.count().desc())).all()
    return [{"kind": k, "count": n} for k, n in rows]


@router.get("/tags")
def tags(limit: int = 300, session: Session = Depends(get_session)):
    """Every concept tag with how many items carry it, most used first."""
    sub = select(func.unnest(Reel.tags).label("tag")).where(Reel.status == "ready").subquery()
    rows = session.execute(select(sub.c.tag, func.count()).group_by(sub.c.tag)
                           .order_by(func.count().desc(), sub.c.tag).limit(max(1, min(limit, 1000)))).all()
    return [{"tag": t, "count": n} for t, n in rows]


@router.get("/techniques")
def techniques(session: Session = Depends(get_session)):
    """Editing / VFX techniques found by the craft step, with how many videos use each."""
    rows = session.execute(text("""
        SELECT t AS technique, count(*) AS n FROM reels,
               jsonb_array_elements_text(coalesce(features->'craft'->'style_tags', '[]'::jsonb)) AS t
        WHERE status = 'ready' GROUP BY t ORDER BY n DESC, t""")).all()
    return [{"technique": r.technique, "count": r.n} for r in rows]


@router.get("/timeline")
def timeline(session: Session = Depends(get_session)):
    local = func.timezone(get_settings().timezone, Reel.created_at)
    month = func.to_char(func.date_trunc("month", local), "YYYY-MM")
    rows = session.execute(select(month, func.count()).group_by(month).order_by(month.desc())).all()
    return [{"month": m, "count": n} for m, n in rows]


@router.get("/resurface")
def resurface(session: Session = Depends(get_session)):
    """One older item, stable for the day, to bump into again."""
    reel = session.scalar(
        select(Reel).where(Reel.status == "ready", Reel.created_at < func.now() - text("interval '14 days'"))
        .order_by(func.md5(func.concat(Reel.id, func.current_date()))).limit(1))
    return {"item": reel_card(reel) if reel else None}
