"""Browse facets over the items the user can see in `scope` (all | personal | vault:<id>)."""
from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.schemas import reel_card
from app.auth import current_user, require_auth
from app.config import get_settings
from app.db import get_session
from app.models import Creator, Reel, User
from app.vaults import resolve_scope, visible, visible_params, visible_sql

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


@router.get("/creators")
def creators(scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    sc = resolve_scope(session, user, scope)
    rows = session.execute(
        select(Creator, func.count(Reel.id)).join(Reel, Reel.creator_id == Creator.id).where(visible(sc))
        .group_by(Creator.id).order_by(func.count(Reel.id).desc(), Creator.handle)).all()
    return [{"id": c.id, "handle": c.handle, "name": c.display_name, "platform": c.platform, "url": c.profile_url,
             "followed": c.followed, "count": n} for c, n in rows]


@router.get("/sources")
def sources(scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    sc = resolve_scope(session, user, scope)
    rows = session.execute(select(Reel.kind, func.count()).where(visible(sc)).group_by(Reel.kind)
                           .order_by(func.count().desc())).all()
    return [{"kind": k, "count": n} for k, n in rows]


@router.get("/tags")
def tags(limit: int = 300, scope: str = "all", user: User = Depends(current_user),
         session: Session = Depends(get_session)):
    """Every concept tag with how many items carry it, most used first."""
    sc = resolve_scope(session, user, scope)
    sub = select(func.unnest(Reel.tags).label("tag")).where(Reel.status == "ready", visible(sc)).subquery()
    rows = session.execute(select(sub.c.tag, func.count()).group_by(sub.c.tag)
                           .order_by(func.count().desc(), sub.c.tag).limit(max(1, min(limit, 1000)))).all()
    return [{"tag": t, "count": n} for t, n in rows]


@router.get("/techniques")
def techniques(scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Editing / VFX techniques found by the craft step, with how many videos use each."""
    sc = resolve_scope(session, user, scope)
    rows = session.execute(text("""
        SELECT t AS technique, count(*) AS n FROM reels r,
               jsonb_array_elements_text(coalesce(r.features->'craft'->'style_tags', '[]'::jsonb)) AS t
        WHERE r.status = 'ready' AND """ + visible_sql("r") + """ GROUP BY t ORDER BY n DESC, t"""),
        visible_params(sc)).all()
    return [{"technique": r.technique, "count": r.n} for r in rows]


@router.get("/timeline")
def timeline(scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    sc = resolve_scope(session, user, scope)
    local = func.timezone(get_settings().timezone, Reel.created_at)
    month = func.to_char(func.date_trunc("month", local), "YYYY-MM")
    rows = session.execute(select(month, func.count()).where(visible(sc)).group_by(month).order_by(month.desc())).all()
    return [{"month": m, "count": n} for m, n in rows]


@router.get("/resurface")
def resurface(scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    """One older item, stable for the day, to bump into again."""
    sc = resolve_scope(session, user, scope)
    reel = session.scalar(
        select(Reel).where(Reel.status == "ready", Reel.created_at < func.now() - text("interval '14 days'"), visible(sc))
        .order_by(func.md5(func.concat(Reel.id, func.current_date()))).limit(1))
    return {"item": reel_card(reel, user.id) if reel else None}
