"""Deeper: the nodes researched from a save, a node's page, and "Go deeper" (app.research).

A node is visible to whoever can see one of the saves it hangs off (vault visibility, like everything else); a node
nobody can reach through a visible save is a 404. Starting research changes shared content, so it needs an editor
of a vault holding the save (as reprocessing does)."""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.auth import current_user, require_auth, require_owner
from app.config import get_settings
from app.db import get_session
from app.models import Node, Reel, ReelNode, User
from app.research import queue_item, queue_node, research_status
from app.vaults import at_least, best_role, get_visible_reel, reel_vault_roles, resolve_scope, visible, writable_reel

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])


def node_card(n: Node) -> dict:
    return {"id": n.id, "name": n.name, "kind": n.kind, "summary": n.summary, "status": n.status,
            "year": ((n.meta or {}).get("paper") or {}).get("year"), "sources": len(n.sources or [])}


def deeper_for(session: Session, reel: Reel) -> dict:
    """The "Deeper" section of a save: research status and its nodes (direct ones first, then ones found by going
    deeper from them)."""
    links = session.scalars(select(ReelNode).where(ReelNode.reel_id == reel.id)
                            .order_by(ReelNode.via_node_id.is_not(None), ReelNode.position)).all()
    st = research_status(reel) or {}
    return {
        "status": st.get("status"), "error": st.get("error"), "mode": get_settings().research.mode,
        "nodes": [node_card(link.node) | {"mention": link.mention, "check": link.check, "via_node_id": link.via_node_id}
                  for link in links if link.node.status == "ready"],
    }


@router.get("/reels/{reel_id}/deeper")
def get_deeper(reel_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    return deeper_for(session, get_visible_reel(session, resolve_scope(session, user), reel_id))


@router.post("/reels/{reel_id}/research")
def research_reel(reel_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Go deeper on a save (again): finds what it mentions that isn't researched yet, and refreshes stale notes."""
    reel = writable_reel(session, user.id, reel_id)
    if reel.status != "ready":
        raise HTTPException(status_code=409, detail="It's still being understood — try again when it's ready.")
    if get_settings().research.mode == "off":
        raise HTTPException(status_code=409, detail="Deeper is turned off in Settings › Pipeline.")
    if (research_status(reel) or {}).get("status") not in ("queued", "running"):
        queue_item(session, reel)
    session.commit()
    return deeper_for(session, reel)


def _visible_node(session: Session, user: User, node_id: int) -> tuple[Node, list[Reel]]:
    node = session.get(Node, node_id)
    scope = resolve_scope(session, user)
    reels = list(session.scalars(select(Reel).join(ReelNode, ReelNode.reel_id == Reel.id)
                                 .where(ReelNode.node_id == node_id, visible(scope)).order_by(Reel.created_at.desc())))
    if node is None or not reels:
        raise HTTPException(status_code=404, detail="Not found")
    return node, reels


@router.get("/nodes/{node_id}")
def get_node(node_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    from app.api.schemas import reel_card

    node, reels = _visible_node(session, user, node_id)
    ids = [r.id for r in reels]
    links = {l.reel_id: l for l in session.scalars(select(ReelNode).where(ReelNode.node_id == node_id,
                                                                          ReelNode.reel_id.in_(ids)))}
    # nodes found by going deeper from this one, and the ones this was found from (through the same saves)
    children = session.scalars(select(Node).join(ReelNode, ReelNode.node_id == Node.id)
                               .where(ReelNode.via_node_id == node_id, ReelNode.reel_id.in_(ids), Node.status == "ready")
                               .distinct()).all()
    parent_ids = {l.via_node_id for l in links.values() if l.via_node_id}
    parents = session.scalars(select(Node).where(Node.id.in_(parent_ids or {-1}))).all()
    can_edit = any(at_least(best_role(reel_vault_roles(session, user.id, r.id).values()), "editor") for r in reels)
    meta = node.meta or {}
    return node_card(node) | {
        "body": node.body, "facts": node.facts or [], "source_list": node.sources or [], "leads": node.leads or [],
        "paper": meta.get("paper"), "researched_at": node.researched_at.isoformat() if node.researched_at else None,
        "expanding": bool(meta.get("expanding")), "expanded_at": meta.get("expanded_at"), "can_edit": can_edit,
        "saves": [reel_card(r, user.id) | {"mention": links[r.id].mention, "check": links[r.id].check}
                  for r in reels if r.id in links],
        "children": [node_card(c) for c in children if c.id != node_id],
        "parents": [node_card(p) for p in parents],
    }


@router.post("/nodes/{node_id}/research")
def expand_node(node_id: int, user: User = Depends(current_user), session: Session = Depends(get_session)):
    """Go deeper from a node: research its leads; what's found hangs off the same saves."""
    node, reels = _visible_node(session, user, node_id)
    if not any(at_least(best_role(reel_vault_roles(session, user.id, r.id).values()), "editor") for r in reels):
        raise HTTPException(status_code=403, detail="Only editors of a vault holding this can go deeper.")
    if get_settings().research.mode == "off":
        raise HTTPException(status_code=409, detail="Deeper is turned off in Settings › Pipeline.")
    if not (node.meta or {}).get("expanding"):
        queue_node(session, node)
    session.commit()
    return {"expanding": True}


class Backfill(BaseModel):
    limit: int = Field(20, ge=1, le=1000)


def _unresearched():
    return or_(Reel.features.is_(None), ~Reel.features.has_key("research"))


@router.post("/research/backfill")
def backfill(body: Backfill, owner: User = Depends(require_owner), session: Session = Depends(get_session)):
    """Queue Deeper for saves that were never researched, newest first (owner only: it can be a lot of AI calls)."""
    reels = session.scalars(select(Reel).where(Reel.status == "ready", _unresearched())
                            .order_by(Reel.created_at.desc()).limit(body.limit)).all()
    for r in reels:
        queue_item(session, r)
    session.commit()
    left = session.scalar(select(Reel.id).where(Reel.status == "ready", _unresearched()).limit(1))
    return {"queued": len(reels), "more": left is not None}
