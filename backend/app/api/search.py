from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import reel_card
from app.auth import current_user, require_auth
from app.db import get_session
from app.deps import get_embedder, get_reranker, get_translator
from app.search_query import interpret_query
from app.models import Reel, User
from app.search import Filters, hybrid_search
from app.vaults import resolve_scope, visible

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


@router.get("/search")
def search(q: str = "", kind: list[str] | None = Query(None), topic_id: list[int] | None = Query(None),
           creator_id: int | None = None, scope: str = "all", user: User = Depends(current_user),
           session: Session = Depends(get_session)):
    """Hybrid search over what the user can see in `scope` (all | personal | vault:<id>)."""
    sc = resolve_scope(session, user, scope)
    if not q.strip():
        return {"items": []}
    query = interpret_query(q, get_translator())
    hits = hybrid_search(session, get_embedder(), query, limit=30,
                         filters=Filters.for_scope(sc, kinds=kind, topic_ids=topic_id, creator_id=creator_id),
                         reranker=get_reranker())
    reels = {r.id: r for r in session.scalars(select(Reel).where(Reel.id.in_([h.reel_id for h in hits]), visible(sc)))}
    return {"items": [reel_card(reels[h.reel_id], user.id) | {"snippet": h.snippet, "match": h.chunk_kind}
                      for h in hits if h.reel_id in reels],
            "interpreted_as": query if query != q.strip() else None}
