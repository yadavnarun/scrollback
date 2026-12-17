from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import current_user, require_auth
from app.db import get_session
from app.models import Event, Insight, Reel, ReviewCard, User
from app.vaults import resolve_scope, visible
from app.learning import record  # self-learning signals
from app.review import _local_midnight, due_today, ensure_card, preview, schedule, streak

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])
REGRADE_GUARD = timedelta(seconds=60)  # a card graded again this soon is a double tap / retry, not a new review


def _card_out(c: ReviewCard) -> dict:
    r = c.insight.reel
    return {"id": c.id, "question": c.insight.question, "answer": c.insight.answer, "insight": c.insight.text,
            "reel_id": r.id, "reel_title": r.title or r.source_title, "kind": r.kind,
            "thumb_url": f"/media/{r.id}/thumb" if r.thumb_path else None, "reps": c.reps,
            "interval_days": c.interval_days or 0, "ease": c.ease or 2.5,
            "at_s": c.insight.at_s, "insight_kind": c.insight.kind, "has_video": bool(r.video_path), "url": r.url,
            # days until the card comes back for each grade (FSRS) — the button labels
            "next_intervals": preview(c)}


@router.get("/review/today")
def today(limit: int | None = None, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Today's Recall for the signed-in user (cards and schedules are personal)."""
    from app.review import daily_limit

    limit = daily_limit() if limit is None else max(1, min(limit, 100))
    cards = due_today(session, user.id, limit)
    midnight = _local_midnight()
    reviewed = session.scalar(select(func.count()).select_from(ReviewCard)
                              .where(ReviewCard.user_id == user.id, ReviewCard.last_reviewed_at >= midnight)) or 0
    # Earliest card due after today's batch, for the "next recall" line on the finish screen.
    active = (select(func.min(ReviewCard.due_at)).join(Insight).join(Reel)
              .where(ReviewCard.user_id == user.id, ReviewCard.suspended.is_(False), Reel.status == "ready",
                     Insight.question.is_not(None), visible(resolve_scope(session, user)),
                     ReviewCard.id.not_in([c.id for c in cards] or [-1])))
    next_due = session.scalar(active)
    if next_due is not None:
        # Every card due today is in this batch unless the daily limit cut it off, so a leftover card due before
        # tomorrow waits for tomorrow's batch: never report a time in the past (or later today).
        next_due = max(next_due, midnight + timedelta(days=1))
    return {"cards": [_card_out(c) for c in cards], "reviewed_today": reviewed, "daily_limit": limit,
            "next_due_at": next_due.isoformat() if next_due else None, "streak": streak(session, user.id)}


class Grade(BaseModel):
    grade: Literal["forgot", "fuzzy", "good"]
    # when it was answered on the device: a grade re-sent later (the app keeps unsent ones and retries on the next
    # visit) that the card has already moved past is a duplicate, not a second review
    at: datetime | None = None


@router.post("/review/{card_id}")
def grade(card_id: int, body: Grade, user: User = Depends(current_user), session: Session = Depends(get_session)):
    card = session.get(ReviewCard, card_id, with_for_update=True)  # two taps at once: the second waits, then no-ops
    if card is None or card.user_id != user.id:
        raise HTTPException(status_code=404, detail="Card not found")
    last = card.last_reviewed_at
    # The device's answer time identifies the review: a grade re-sent with the same `at` already landed. (Matched
    # exactly, never compared with the server's clock, which the device's may differ from.)
    at = _aware(body.at).astimezone(timezone.utc).isoformat(timespec="milliseconds") if body.at else None
    if at and session.scalar(select(Event.id).where(Event.kind == "recall_grade", Event.user_id == user.id,
                                                    Event.insight_id == card.insight_id,
                                                    Event.data.contains({"at": at})).limit(1)):
        return {"id": card.id, "due_at": card.due_at.isoformat(), "interval_days": card.interval_days, "duplicate": True}
    if last is not None and datetime.now(timezone.utc) - _aware(last) < REGRADE_GUARD:
        prev = session.scalar(select(Event).where(Event.kind == "recall_grade", Event.insight_id == card.insight_id,
                                                  Event.user_id == user.id)
                              .order_by(Event.id.desc()).limit(1))
        if prev is None or prev.data.get("grade") == body.grade or not prev.data.get("before"):
            # A double tap or a client retry of a grade that already landed: keep the schedule it set.
            return {"id": card.id, "due_at": card.due_at.isoformat(), "interval_days": card.interval_days, "duplicate": True}
        # A different grade right after (undo, then re-grade): replace the last review instead of stacking a second one.
        _restore(card, prev.data["before"])
        session.delete(prev)
    before = _snapshot(card)
    schedule(card, body.grade)
    record(session, "recall_grade", user_id=user.id, reel_id=card.insight.reel_id, insight_id=card.insight_id, grade=body.grade, reps=card.reps,
           before=before, **({"at": at} if at else {}))
    session.commit()
    return {"id": card.id, "due_at": card.due_at.isoformat(), "interval_days": card.interval_days, "duplicate": False}


def _aware(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


class Toggle(BaseModel):
    on: bool


@router.post("/insights/{insight_id}/recall")
def toggle_recall(insight_id: int, body: Toggle, user: User = Depends(current_user),
                  session: Session = Depends(get_session)):
    """Star / unstar a key point: adds it to (or pauses it in) the signed-in user's own Recall."""
    ins = visible_insight(session, user, insight_id)
    card = ins.card_of(user.id)
    if body.on:
        if not ins.question:
            ins.question, ins.answer = "What do you remember about this?", ins.text
        card = ensure_card(ins, user.id)
    elif card is not None:
        card.suspended = True
    record(session, "recall_on" if body.on else "recall_off", user_id=user.id, reel_id=ins.reel_id, insight_id=ins.id,
           text=ins.text)
    session.commit()
    return {"id": ins.id, "in_recall": bool(card and not card.suspended)}


def visible_insight(session: Session, user: User, insight_id: int) -> Insight:
    """The key point, if its item is visible to the user (else 404)."""
    ins = session.scalar(select(Insight).join(Reel).where(Insight.id == insight_id, visible(resolve_scope(session, user))))
    if ins is None:
        raise HTTPException(status_code=404, detail="Insight not found")
    return ins


_SNAP = ("due_at", "interval_days", "ease", "reps", "lapses", "last_reviewed_at", "stability", "difficulty", "state", "step")


def _snapshot(card: ReviewCard) -> dict:
    """The card's schedule before a grade, JSON-safe, so a quick re-grade can replace that grade."""
    out = {}
    for f in _SNAP:
        v = getattr(card, f, None)
        out[f] = v.isoformat() if isinstance(v, datetime) else v
    return out


def _restore(card: ReviewCard, snap: dict) -> None:
    for f, v in snap.items():
        if f in ("due_at", "last_reviewed_at") and isinstance(v, str):
            v = datetime.fromisoformat(v)
        setattr(card, f, v)


# ---------------------------------------------------------------------------------------------------- Anki export

def _clock(s: float) -> str:
    s = int(s)
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


def _field(html: str) -> str:
    """One field of a tab-separated Anki note: no tabs or line breaks."""
    return html.replace("\t", " ").replace("\r", "").replace("\n", "<br>")


def anki_notes(session: Session, user: User, origin: str) -> str:
    """The user's Recall cards as an Anki text import (Anki 2.1.55+ reads the # header lines): one Basic note per
    card, front = the question, back = the answer with a link to the save (and the moment in it). Each note's GUID is
    stable (sb-<insight id>), so importing again updates the notes instead of adding copies; topics become tags.
    Scheduling starts fresh in Anki. The sample library is left out."""
    from html import escape

    from app.sample import is_sample

    def text(s: str) -> str:  # element text: <, >, & and " (a field starting with " would be read as a quoted field);
        return escape(s, quote=False).replace('"', "&quot;")  # apostrophes stay readable in Anki's editor

    cards = session.scalars(
        select(ReviewCard).join(Insight).join(Reel)
        .where(ReviewCard.user_id == user.id, ReviewCard.suspended.is_(False), Reel.status == "ready",
               Insight.question.is_not(None), visible(resolve_scope(session, user)))
        .order_by(Reel.created_at, Insight.position)).all()
    lines = ["#separator:tab", "#html:true", "#notetype:Basic", "#deck:Scrollback", "#guid column:1",
             "#tags column:4", "#columns:GUID\tFront\tBack\tTags"]
    for c in cards:
        i, r = c.insight, c.insight.reel
        if is_sample(r):
            continue
        title = text(r.title or r.source_title or "Untitled")
        where = f" · {_clock(i.at_s)}" if i.at_s else ""
        source = f' · <a href="{escape(r.url)}">source</a>' if r.url else ""
        back = (f"{text(i.answer or i.text)}<br><br>"
                f'<small>From <a href="{escape(origin)}/reels/{r.id}">{title}</a>{where}{source}</small>')
        tags = " ".join(sorted({"scrollback", *("scrollback::" + "_".join(t.name.split()) for t in r.topics)}))
        lines.append("\t".join([f"sb-{i.id}", _field(text(i.question)), _field(back), tags]))
    return "\n".join(lines) + "\n"


@router.get("/review/anki.txt")
def anki_export(request: Request, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Download the Recall cards for Anki (File › Import)."""
    origin = str(request.base_url).rstrip("/")
    stamp = datetime.now().strftime("%Y-%m-%d")
    return Response(anki_notes(session, user, origin), media_type="text/plain; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="scrollback-recall-{stamp}.txt"'})
