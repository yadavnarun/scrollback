"""The knowledge graph: saves, Deeper nodes and shared names, with explained connections, mentions and themes.

GET /api/graph                 — everything the user can see in `scope` (for the Graph screen)
GET /api/graph?focus=reel:12   — a local graph around one save or node (`depth` hops; item and node pages)
GET /api/themes, /api/themes/{id}, POST /api/themes/rebuild — the emergent themes (app.themes)
"""
import collections

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.schemas import card_options, reel_card
from app.auth import current_user, require_auth
from app.connect import link_kind
from app.db import get_session
from app.models import Node, Reel, ReelLink, ReelNode, Theme, User, theme_items
from app.vaults import resolve_scope, visible

router = APIRouter(prefix="/api", dependencies=[Depends(require_auth)])
MAX_NAME_SHARE = 25  # a name on more saves than this is a hub that says nothing ("YouTube")


def _title(r: Reel) -> str:
    return r.title or r.source_title or "Untitled"


def _themes_of(session: Session, user_id: int, reel_ids: list[int]) -> tuple[dict[int, int], dict[int, int], list[Theme]]:
    themes = list(session.scalars(select(Theme).where(Theme.user_id == user_id).order_by(Theme.level, Theme.size.desc())))
    top, sub = {}, {}
    level = {t.id: t.level for t in themes}
    for tid, rid in session.execute(select(theme_items.c.theme_id, theme_items.c.reel_id)
                                    .where(theme_items.c.theme_id.in_([t.id for t in themes] or [-1]),
                                           theme_items.c.reel_id.in_(reel_ids or [-1]))):
        (top if level[tid] == 1 else sub)[rid] = tid
    return top, sub, themes


SIMILAR_K = 2  # each save's nearest saves by meaning, when clearly closer than usual


def _similar_edges(session: Session, ids: list[int], have: set[tuple[str, str]]) -> list[dict]:
    import numpy as np

    from app.themes import item_vectors

    vec = item_vectors(session, ids)
    if len(vec) < 4:
        return []
    vids = list(vec)
    m = np.stack([vec[i] for i in vids])
    sims = m @ m.T
    upper = sims[np.triu_indices(len(vids), 1)]
    floor = float(np.percentile(upper, 90))  # only pairs closer than 90% of all pairs
    out, seen = [], set(have) | {(b, a) for a, b in have}
    for a, i in enumerate(vids):
        for b in np.argsort(-sims[a])[1:SIMILAR_K + 1]:
            if sims[a, b] < floor:
                break
            pair = (f"r{i}", f"r{vids[b]}")
            if pair in seen:
                continue
            seen |= {pair, pair[::-1]}
            out.append({"source": pair[0], "target": pair[1], "type": "similar", "score": round(float(sims[a, b]), 3)})
    return out


def build_graph(session: Session, user: User, scope: str = "all") -> dict:
    sc = resolve_scope(session, user, scope)
    reels = list(session.scalars(select(Reel).options(*card_options()).where(Reel.status == "ready", visible(sc))))
    ids = [r.id for r in reels]
    top, sub, themes = _themes_of(session, user.id, ids)
    nodes: list[dict] = []
    edges: list[dict] = []
    for r in reels:
        nodes.append({"id": f"r{r.id}", "type": "save", "ref": r.id, "label": _title(r), "kind": r.kind,
                      "theme": top.get(r.id), "subtheme": sub.get(r.id),
                      "topic": r.topics[0].name if r.topics else None,
                      "thumb": f"/media/{r.id}/thumb" if r.thumb_path else None})
    for link in session.scalars(select(ReelLink).where(ReelLink.reel_id.in_(ids or [-1]), ReelLink.other_id.in_(ids or [-1]))):
        edges.append({"source": f"r{link.reel_id}", "target": f"r{link.other_id}", "type": "link",
                      "kind": link_kind(link), "label": link.reason})
    edges += _similar_edges(session, ids, {(e["source"], e["target"]) for e in edges})
    mentions = list(session.scalars(select(ReelNode).where(ReelNode.reel_id.in_(ids or [-1]))))
    node_ids = {m.node_id for m in mentions} | {m.via_node_id for m in mentions if m.via_node_id}
    research = {n.id: n for n in session.scalars(select(Node).where(Node.id.in_(node_ids or {-1}), Node.status == "ready"))}
    for n in research.values():
        nodes.append({"id": f"n{n.id}", "type": "node", "ref": n.id, "label": n.name, "kind": n.kind})
    seen_via = set()
    for m in mentions:
        if m.node_id not in research:
            continue
        if m.via_node_id and m.via_node_id in research:
            if (m.via_node_id, m.node_id) not in seen_via:
                seen_via.add((m.via_node_id, m.node_id))
                edges.append({"source": f"n{m.via_node_id}", "target": f"n{m.node_id}", "type": "via"})
        else:
            edges.append({"source": f"r{m.reel_id}", "target": f"n{m.node_id}", "type": "mention",
                          "verdict": (m.check or {}).get("verdict")})
    # names (entities) shared by several saves become small hub nodes — unless a Deeper node already is that thing
    node_names = {n.name.lower(): n.id for n in research.values()}
    mentioned = {(m.reel_id, m.node_id) for m in mentions}
    by_name: dict[str, list[int]] = collections.defaultdict(list)
    shown: dict[str, str] = {}
    for r in reels:
        for e in (r.features or {}).get("entities") or []:
            k = e.lower()
            shown.setdefault(k, e)
            if r.id not in by_name[k]:
                by_name[k].append(r.id)
    for k, rs in by_name.items():
        if k in node_names:
            for rid in rs:  # the save mentions a researched thing by name: link it even if Deeper didn't pick it
                if (rid, node_names[k]) not in mentioned:
                    edges.append({"source": f"r{rid}", "target": f"n{node_names[k]}", "type": "mention"})
            continue
        if 2 <= len(rs) <= MAX_NAME_SHARE:
            nid = f"e:{k}"
            nodes.append({"id": nid, "type": "name", "label": shown[k]})
            edges += [{"source": f"r{rid}", "target": nid, "type": "name"} for rid in rs]
    return {
        "nodes": nodes, "edges": edges,
        "themes": [{"id": t.id, "name": t.name, "description": t.description, "level": t.level,
                    "parent_id": t.parent_id, "size": t.size} for t in themes],
    }


def _local(g: dict, focus: str, depth: int) -> dict:
    adj: dict[str, set[str]] = collections.defaultdict(set)
    for e in g["edges"]:
        adj[e["source"]].add(e["target"])
        adj[e["target"]].add(e["source"])
    keep, frontier = {focus}, {focus}
    for _ in range(depth):
        nxt = set()
        for x in frontier:
            # don't walk through name hubs at depth > 1: one shared name would pull in half the library
            if x.startswith("e:") and x != focus:
                continue
            nxt |= adj[x]
        frontier = nxt - keep
        keep |= nxt
    return {**g, "nodes": [n for n in g["nodes"] if n["id"] in keep],
            "edges": [e for e in g["edges"] if e["source"] in keep and e["target"] in keep]}


@router.get("/graph")
def graph(scope: str = "all", focus: str | None = None, depth: int = 1, user: User = Depends(current_user),
          session: Session = Depends(get_session)):
    g = build_graph(session, user, scope)
    if focus:
        kind, _, ref = focus.partition(":")
        fid = {"reel": "r", "node": "n"}.get(kind, "") + ref
        if not any(n["id"] == fid for n in g["nodes"]):
            raise HTTPException(status_code=404, detail="Not found")
        g = _local(g, fid, max(1, min(depth, 3)))
    return g


# ---------- themes ----------

@router.get("/themes")
def list_themes(scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    """The user's themes (broad, each with its sub-themes) with a few typical saves, counted within `scope`."""
    sc = resolve_scope(session, user, scope)
    themes = list(session.scalars(select(Theme).where(Theme.user_id == user.id).order_by(Theme.size.desc())))
    vis = {r.id: r for r in session.scalars(select(Reel).options(*card_options()).join(theme_items, theme_items.c.reel_id == Reel.id)
                                             .where(theme_items.c.theme_id.in_([t.id for t in themes] or [-1]), visible(sc)))}
    members: dict[int, list[int]] = collections.defaultdict(list)
    for tid, rid in session.execute(select(theme_items.c.theme_id, theme_items.c.reel_id)
                                    .where(theme_items.c.theme_id.in_([t.id for t in themes] or [-1]))):
        if rid in vis:
            members[tid].append(rid)

    def out(t: Theme) -> dict:
        rs = sorted((vis[i] for i in members[t.id]), key=lambda r: r.created_at, reverse=True)
        return {"id": t.id, "name": t.name, "description": t.description, "terms": t.terms or [], "count": len(rs),
                "level": t.level, "items": [reel_card(r, user.id) for r in rs[:4]]}
    tops = [t for t in themes if t.level == 1 and members[t.id]]
    from app.models import Job

    building = session.scalar(select(Job.id).where(Job.kind.like("build_themes%"), Job.status.in_(("pending", "running"))).limit(1))
    return {"themes": [out(t) | {"subthemes": [out(s) for s in themes if s.parent_id == t.id and members[s.id]]} for t in tops],
            "updated_at": max((t.updated_at for t in themes), default=None), "building": building is not None}


@router.get("/themes/{theme_id}")
def get_theme(theme_id: int, scope: str = "all", user: User = Depends(current_user), session: Session = Depends(get_session)):
    t = session.get(Theme, theme_id)
    if t is None or t.user_id != user.id:
        raise HTTPException(status_code=404, detail="Theme not found")
    sc = resolve_scope(session, user, scope)
    rs = list(session.scalars(select(Reel).options(*card_options()).join(theme_items, theme_items.c.reel_id == Reel.id)
                              .where(theme_items.c.theme_id == t.id, visible(sc)).order_by(Reel.created_at.desc())))
    subs = session.scalars(select(Theme).where(Theme.parent_id == t.id).order_by(Theme.size.desc())).all()
    parent = session.get(Theme, t.parent_id) if t.parent_id else None
    return {"id": t.id, "name": t.name, "description": t.description, "terms": t.terms or [], "level": t.level,
            "parent": {"id": parent.id, "name": parent.name} if parent else None,
            "subthemes": [{"id": s.id, "name": s.name, "count": s.size} for s in subs],
            "items": [reel_card(r, user.id) for r in rs]}


@router.post("/themes/rebuild")
def rebuild(user: User = Depends(current_user), session: Session = Depends(get_session)):
    from app import jobs
    from app.themes import themes_kind

    jobs.enqueue(session, None, kind=themes_kind(user.id))
    session.commit()
    return {"queued": True}
