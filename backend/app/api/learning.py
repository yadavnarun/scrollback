"""Self-learning API: behaviour signals from the phone, key-point feedback, and the learned owner profile."""
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import jobs
from app.auth import current_user, require_auth
from app.db import get_session
from app.learning import CLIENT_KINDS, record
from app.models import Event, Insight, Reel, User
from app.profile import get_profile, profile_kind, rebuild_pending, set_owner_edit
from app.vaults import resolve_scope, visible, visible_ids

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])

MAX_BATCH = 50


class EventIn(BaseModel):
    kind: str = Field(max_length=40)
    reel_id: int | None = None
    insight_id: int | None = None
    data: dict | None = None


class EventsIn(BaseModel):
    events: list[EventIn] = Field(default_factory=list, max_length=200)


@router.post("/events")
def post_events(body: EventsIn, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """A batch of client-side signals (item opened, dwell, source opened, search click, ask). Unknown kinds dropped;
    ids of items the user can't see are dropped from the signal."""
    batch = [e for e in body.events[:MAX_BATCH] if e.kind in CLIENT_KINDS]
    scope = resolve_scope(session, user)
    known = visible_ids(session, scope, {e.reel_id for e in batch})
    ins_ids = {e.insight_id for e in batch if e.insight_id is not None}
    known_ins = set(session.scalars(select(Insight.id).join(Reel).where(Insight.id.in_(ins_ids), visible(scope)))) \
        if ins_ids else set()
    n = 0
    for e in batch:
        data = {k: v for k, v in (e.data or {}).items() if k not in ("reel_id", "insight_id")}
        if record(session, e.kind, user_id=user.id, reel_id=e.reel_id if e.reel_id in known else None,
                  insight_id=e.insight_id if e.insight_id in known_ins else None, **data):
            n += 1
    session.commit()
    return {"recorded": n, "dropped": len(body.events) - n}


class FeedbackIn(BaseModel):
    feedback: Literal["not_useful"] | None


@router.patch("/insights/{insight_id}")
def insight_feedback(insight_id: int, body: FeedbackIn, user: User = Depends(current_user),
                     session: Session = Depends(get_session)):
    """'Not useful' on a key point: remembered for learning, de-emphasised, and kept out of the user's Recall.
    The flag is on the shared key point, so it needs an editor of a vault holding the item."""
    from app.vaults import writable_reel

    ins = session.scalar(select(Insight).join(Reel).where(Insight.id == insight_id,
                                                          visible(resolve_scope(session, user))))
    if ins is None:
        raise HTTPException(status_code=404, detail="Key point not found")
    writable_reel(session, user.id, ins.reel_id, "Key point")
    card = ins.card_of(user.id)
    suspended = False
    if body.feedback == "not_useful" and ins.feedback != "not_useful":
        if card is not None and not card.suspended:
            card.suspended, suspended = True, True
    elif body.feedback is None and ins.feedback == "not_useful":
        # Undo: bring back the Recall card only if marking it not useful is what took it out.
        last = session.scalar(select(Event).where(Event.insight_id == ins.id, Event.kind == "insight_feedback",
                                                  Event.user_id == user.id)
                              .order_by(Event.id.desc()).limit(1))
        if last and (last.data or {}).get("card_suspended") and card is not None:
            card.suspended = False
    if body.feedback != ins.feedback:
        record(session, "insight_feedback", user_id=user.id, reel_id=ins.reel_id, insight_id=ins.id,
               value=body.feedback, text=ins.text, card_suspended=suspended)
    ins.feedback = body.feedback
    session.commit()
    return {"id": ins.id, "feedback": ins.feedback, "in_recall": bool(card and not card.suspended)}


def _profile_out(session: Session, user_id: int) -> dict:
    p = get_profile(session, user_id)
    total = session.scalar(select(func.count()).select_from(Event).where(Event.user_id == user_id)) or 0
    if p is None:
        return {"markdown": "", "learned_markdown": "", "edited": False, "built_at": None, "signals_count": 0,
                "signals_total": total, "items_count": 0, "prompt_context": "",
                "rebuilding": rebuild_pending(session, user_id)}
    return {"markdown": p.owner_edited_markdown or p.markdown, "learned_markdown": p.markdown,
            "edited": bool(p.owner_edited_markdown), "built_at": p.built_at.isoformat() if p.built_at else None,
            "edited_at": p.edited_at.isoformat() if p.edited_at else None, "signals_count": p.signals_count,
            "signals_total": total, "items_count": p.items_count, "prompt_context": p.prompt_context,
            "rebuilding": rebuild_pending(session, user_id)}


@router.get("/profile")
def profile(user: User = Depends(current_user), session: Session = Depends(get_session)):
    """What the app has learned about the signed-in user (each member has their own)."""
    return _profile_out(session, user.id)


class ProfileEdit(BaseModel):
    markdown: str | None = Field(default=None, max_length=8000)


@router.put("/profile")
def edit_profile(body: ProfileEdit, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """The user's own words win. Empty/null resets to the learned profile."""
    set_owner_edit(session, body.markdown, user_id=user.id)
    session.commit()
    return _profile_out(session, user.id)


@router.post("/profile/rebuild", status_code=202)
def rebuild(user: User = Depends(current_user), session: Session = Depends(get_session)):
    jobs.enqueue(session, None, kind=profile_kind(user.id))
    session.commit()
    return {"queued": True}
