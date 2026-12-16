from datetime import datetime
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import current_user, require_auth
from app.config import get_settings
from app.db import get_session
from app.digest import digest_kind, week_bounds
from app.models import Digest, User
from app.vaults import personal_vault_id, require_role, resolve_scope

router = APIRouter(prefix="/api/digests", dependencies=[Depends(require_auth)])


def _vault(session: Session, user: User, scope: str) -> int:
    sc = resolve_scope(session, user, scope)
    return sc.vault_id or personal_vault_id(session, user.id)


@router.get("")
def list_digests(limit: int = 12, scope: str = "personal", user: User = Depends(current_user),
                 session: Session = Depends(get_session)):
    """Weekly digests of one vault (`scope` personal | vault:<id>; `all` = personal)."""
    from app.citations import live_citations

    vault_id = _vault(session, user, scope)
    sc = resolve_scope(session, user)
    rows = session.scalars(select(Digest).where(Digest.vault_id == vault_id)
                           .order_by(Digest.week_start.desc()).limit(max(1, min(limit, 52))))
    return [{"id": d.id, "vault_id": d.vault_id, "week_start": d.week_start.isoformat(), "markdown": d.markdown,
             "citations": live_citations(session, d.citations, sc),
             "item_count": d.item_count, "created_at": d.created_at.isoformat()} for d in rows]


@router.post("/run", status_code=202)
def run_this_week(scope: str = "personal", user: User = Depends(current_user), session: Session = Depends(get_session)):
    from app import jobs

    vault_id = _vault(session, user, scope)
    require_role(session, user.id, vault_id, "viewer")
    start = week_bounds(datetime.now(ZoneInfo(get_settings().timezone)).date(), get_settings().digest.weekday_index)[0]
    jobs.enqueue(session, None, kind=digest_kind(start, vault_id))
    session.commit()
    return {"queued": True, "week_start": start.isoformat(), "vault_id": vault_id}
