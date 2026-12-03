from datetime import date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_auth
from app.config import get_settings
from app.db import get_session
from app.digest import week_bounds
from app.models import Insight, Practice
from app.learning import record  # self-learning signals

router = APIRouter(prefix="/api/practice", dependencies=[Depends(require_auth)])


def this_week() -> date:
    return week_bounds(datetime.now(ZoneInfo(get_settings().timezone)).date())[0]


def _out(p: Practice) -> dict:
    i, r = p.insight, p.insight.reel
    return {"id": p.id, "insight_id": i.id, "text": i.text, "try_it": i.try_it, "status": p.status,
            "week_start": p.week_start.isoformat(), "reel_id": r.id, "reel_title": r.title or r.source_title,
            "kind": r.kind, "thumb_url": f"/media/{r.id}/thumb" if r.thumb_path else None}


class Plan(BaseModel):
    insight_id: int


@router.post("", status_code=201)
def plan(body: Plan, response: Response, session: Session = Depends(get_session)):
    ins = session.get(Insight, body.insight_id)
    if ins is None:
        raise HTTPException(status_code=404, detail="Insight not found")
    week = this_week()
    open_row = session.scalar(select(Practice).where(Practice.insight_id == ins.id, Practice.status == "planned")
                              .order_by(Practice.week_start.desc()))
    if open_row:  # already on a list (this week, next week, or carried over)
        response.status_code = 200
        return _out(open_row)
    this_weeks = session.scalar(select(Practice).where(Practice.insight_id == ins.id, Practice.week_start == week))
    if this_weeks:  # done/dropped earlier this week — put it back on the list
        this_weeks.status = "planned"
        session.commit()
        response.status_code = 200
        return _out(this_weeks)
    p = Practice(insight_id=ins.id, week_start=week)
    session.add(p)
    record(session, "practice_planned", reel_id=ins.reel_id, insight_id=ins.id, text=ins.text)
    session.commit()
    return _out(p)


@router.get("/week")
def week(session: Session = Depends(get_session)):
    """This week's tactics, plus anything planned earlier and never closed."""
    w = this_week()
    rows = session.scalars(select(Practice).where(
        ((Practice.week_start == w)) | ((Practice.week_start < w) & (Practice.status == "planned")))
        .order_by(Practice.status.desc(), Practice.id)).all()
    return [_out(p) for p in rows]


class Update(BaseModel):
    status: Literal["done", "dropped", "later"]


@router.post("/{pid}")
def update(pid: int, body: Update, session: Session = Depends(get_session)):
    p = session.get(Practice, pid)
    if p is None:
        raise HTTPException(status_code=404, detail="Not found")
    if body.status == "later":
        nxt = this_week() + timedelta(days=7)
        clash = session.scalar(select(Practice).where(Practice.insight_id == p.insight_id, Practice.week_start == nxt))
        if clash and clash.id != p.id:
            session.delete(p)
            p = clash
        else:
            p.week_start = nxt
        p.status = "planned"
    else:
        p.status = body.status
    record(session, f"practice_{body.status}", reel_id=p.insight.reel_id, insight_id=p.insight_id, text=p.insight.text)
    session.commit()
    return _out(p)
