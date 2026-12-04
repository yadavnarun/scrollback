from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import require_auth
from app.config import get_settings
from app.db import get_session
from app.digest import week_bounds
from app.models import Digest

router = APIRouter(prefix="/api/digests", dependencies=[Depends(require_auth)])


@router.get("")
def list_digests(limit: int = 12, session: Session = Depends(get_session)):
    from app.citations import live_citations

    rows = session.scalars(select(Digest).order_by(Digest.week_start.desc()).limit(min(limit, 52)))
    return [{"id": d.id, "week_start": d.week_start.isoformat(), "markdown": d.markdown,
             "citations": live_citations(session, d.citations),
             "item_count": d.item_count, "created_at": d.created_at.isoformat()} for d in rows]


@router.post("/run", status_code=202)
def run_this_week(session: Session = Depends(get_session)):
    from app import jobs

    start = week_bounds(datetime.now(ZoneInfo(get_settings().timezone)).date(), get_settings().digest.weekday_index)[0]
    jobs.enqueue(session, None, kind=f"digest:{start.isoformat()}")
    session.commit()
    return {"queued": True, "week_start": start.isoformat()}
