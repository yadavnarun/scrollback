"""Themes: the shape of a library, found rather than filed.

Topics are one label per save, chosen as it's saved. Themes are emergent: every so often the whole library (as one
user sees it) becomes a weighted graph and communities in it become themes, with sub-themes inside the big ones.

The graph's edges, strongest first:
- a connection the AI explained between two saves (reel_links), weighted by its kind;
- shared Deeper nodes (two saves that mention the same paper, person or tool);
- meaning: each save's nearest neighbours by embedding (mean of its summary + key-point chunks), scaled so only
  the closer-than-usual pairs count (e5 similarities are compressed into ~0.85–0.95);
- shared names (entities) and shared tags, down-weighted when common.

Communities: Louvain (networkx), seeded for stability. Names: one fast-model call for all themes, reusing the
previous name when a theme's members mostly carried over (no renaming churn, no wasted calls).
"""
import collections
import logging
import math
from typing import Protocol

import numpy as np
from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.models import Reel, ReelLink, ReelNode, Theme, theme_items

log = logging.getLogger("reel.themes")

KNN = 6
MIN_THEME = 3          # smaller groups stay unthemed ("loose ends")
SPLIT_AT = 14          # themes bigger than this get sub-themes
RES_TOP, RES_SUB = 1.0, 1.4
SEED = 7
REBUILD_AFTER_NEW = 5  # rebuild once this many saves arrived since the last build
LINK_WEIGHT = {"same_idea": 1.0, "builds_on": 0.9, "example_of": 0.9, "contradicts": 0.8, "same_subject": 0.7,
               "related": 0.5, None: 0.6}


class Namer(Protocol):
    def name(self, clusters: list[dict]) -> list[dict]: ...


class LLMNamer:
    SCHEMA = {"type": "object", "additionalProperties": False, "required": ["themes"], "properties": {"themes": {
        "type": "array", "items": {"type": "object", "additionalProperties": False,
                                   "required": ["n", "name", "description"],
                                   "properties": {"n": {"type": "integer"}, "name": {"type": "string"},
                                                  "description": {"type": "string"}}}}}}

    def name(self, clusters):
        from app.ai import structured
        from app.prompts import render

        data = structured(render("themes", clusters=clusters), self.SCHEMA, task="fast",
                          system=render("themes_system"), timeout=180)
        return data.get("themes") or []


# ---------- the graph ----------

def item_vectors(session: Session, reel_ids: list[int]) -> dict[int, np.ndarray]:
    if not reel_ids:
        return {}
    rows = session.execute(text(
        "SELECT reel_id, embedding::text AS e FROM chunks WHERE reel_id = ANY(:ids) "
        "AND kind IN ('summary', 'insight') AND embedding IS NOT NULL"), {"ids": reel_ids}).all()
    acc: dict[int, list[np.ndarray]] = collections.defaultdict(list)
    for r in rows:
        acc[r.reel_id].append(np.fromstring(r.e.strip("[]"), sep=","))
    out = {}
    for rid, vs in acc.items():
        v = np.mean(vs, axis=0)
        n = np.linalg.norm(v)
        if n:
            out[rid] = v / n
    return out


def _add(g, a, b, w):
    if a == b or w <= 0:
        return
    g.add_edge(a, b, weight=g.get_edge_data(a, b, {}).get("weight", 0.0) + w)


def library_graph(session: Session, reels: list[Reel]):
    """The weighted graph themes are found in (also the source of the app's graph view weights)."""
    import networkx as nx

    ids = [r.id for r in reels]
    idset = set(ids)
    g = nx.Graph()
    g.add_nodes_from(ids)
    vec = item_vectors(session, ids)
    if len(vec) > 2:
        vids = list(vec)
        m = np.stack([vec[i] for i in vids])
        sims = m @ m.T
        upper = sims[np.triu_indices(len(vids), 1)]
        lo, hi = np.percentile(upper, 50), np.percentile(upper, 99.5)
        span = max(hi - lo, 1e-6)
        for a, i in enumerate(vids):
            for b in np.argsort(-sims[a])[1:KNN + 1]:
                w = (sims[a, b] - lo) / span  # 0 at the median pair, ~1 at the closest pairs
                if w > 0.25:
                    _add(g, i, vids[b], min(float(w), 1.2) * 0.8)
    for link in session.scalars(select(ReelLink).where(ReelLink.reel_id.in_(ids), ReelLink.other_id.in_(ids))):
        _add(g, link.reel_id, link.other_id, LINK_WEIGHT.get(link.kind, 0.6))
    by_node = collections.defaultdict(set)
    for rn in session.scalars(select(ReelNode).where(ReelNode.reel_id.in_(ids))):
        by_node[rn.node_id].add(rn.reel_id)
    _shared(g, by_node.values(), 0.7, len(ids))
    by_name, by_tag = collections.defaultdict(set), collections.defaultdict(set)
    for r in reels:
        for e in (r.features or {}).get("entities") or []:
            by_name[e.lower()].add(r.id)
        for t in r.tags or []:
            by_tag[t.lower()].add(r.id)
    _shared(g, by_name.values(), 0.4, len(ids))
    _shared(g, by_tag.values(), 0.25, len(ids))
    assert set(g.nodes) == idset
    return g


def _shared(g, groups, weight, n_items):
    """Saves sharing a thing get an edge; the commoner the thing, the weaker (an idf-style discount)."""
    for members in groups:
        k = len(members)
        if k < 2 or k > max(12, n_items // 6):
            continue
        w = weight * math.log(n_items / k + 1) / math.log(n_items + 1)
        ms = sorted(members)
        for i in range(k):
            for j in range(i + 1, k):
                _add(g, ms[i], ms[j], w)


def communities(g, resolution: float) -> list[set[int]]:
    import networkx as nx

    if g.number_of_edges() == 0:
        return []
    return sorted(nx.community.louvain_communities(g, weight="weight", resolution=resolution, seed=SEED),
                  key=lambda c: (-len(c), min(c)))


def detect(g) -> list[tuple[set[int], list[set[int]]]]:
    """[(theme members, [sub-theme members…])], biggest first; groups under MIN_THEME are left out."""
    out = []
    for top in communities(g, RES_TOP):
        if len(top) < MIN_THEME:
            continue
        subs: list[set[int]] = []
        if len(top) > SPLIT_AT:
            parts = [c for c in communities(g.subgraph(top), RES_SUB) if len(c) >= MIN_THEME]
            if len(parts) >= 2:
                subs = parts
        out.append((top, subs))
    return out


# ---------- naming ----------

def _describe(members: set[int], by_id: dict[int, Reel], g) -> dict:
    tags = collections.Counter(t for r in members for t in (by_id[r].tags or []))
    names = collections.Counter(e for r in members for e in ((by_id[r].features or {}).get("entities") or []))
    central = sorted(members, key=lambda r: -g.degree(r, weight="weight"))[:8]  # the most typical saves
    return {"titles": [by_id[r].title or by_id[r].source_title or "Untitled" for r in central],
            "tags": [t for t, _ in tags.most_common(8)], "names": [n for n, c in names.most_common(5) if c > 1]}


def _jaccard(a: set[int], b: set[int]) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def rebuild_themes(session: Session, user_id: int, namer: Namer | None) -> int:
    """Recompute this user's themes over everything they can see. Returns how many themes (all levels)."""
    from app.vaults import resolve_scope, visible

    sc = resolve_scope(session, user_id)
    reels = list(session.scalars(select(Reel).where(Reel.status == "ready", visible(sc))))
    by_id = {r.id: r for r in reels}
    g = library_graph(session, reels)
    found = detect(g)
    old = list(session.scalars(select(Theme).where(Theme.user_id == user_id)))
    old_members = {t.id: {r.id for r in t.reels} for t in old}

    # every theme / sub-theme to write, with a previous name to keep when members mostly carried over
    plan: list[dict] = []
    for i, (top, subs) in enumerate(found):
        plan.append({"members": top, "level": 1, "parent": None})
        for s in subs:
            plan.append({"members": s, "level": 2, "parent": i})
    used: set[int] = set()
    for p in plan:
        best = max(((t, _jaccard(p["members"], old_members[t.id])) for t in old if t.level == p["level"] and t.id not in used),
                   key=lambda x: x[1], default=(None, 0))
        if best[0] is not None and best[1] >= 0.6:
            used.add(best[0].id)
            p["keep"] = {"name": best[0].name, "description": best[0].description}
    fresh = [i for i, p in enumerate(plan) if "keep" not in p]
    named: dict[int, dict] = {}
    if fresh and namer is not None:
        try:
            clusters = [{"n": i + 1, **_describe(plan[i]["members"], by_id, g)} for i in fresh]
            for t in namer.name(clusters):
                if 1 <= t.get("n", 0) <= len(fresh) and (t.get("name") or "").strip():
                    named[fresh[t["n"] - 1]] = {"name": t["name"].strip()[:60], "description": (t.get("description") or "").strip()[:300]}
        except Exception:  # noqa: BLE001 — unnamed themes fall back to their top tags
            log.exception("naming themes failed")

    session.execute(delete(Theme).where(Theme.user_id == user_id))
    session.flush()
    ids: dict[int, int] = {}
    for i, p in enumerate(plan):
        info = p.get("keep") or named.get(i) or _fallback_name(p["members"], by_id)
        d = _describe(p["members"], by_id, g)
        t = Theme(user_id=user_id, level=p["level"], parent_id=ids.get(p["parent"]) if p["parent"] is not None else None,
                  name=info["name"], description=info.get("description"), terms=d["tags"][:6], size=len(p["members"]))
        session.add(t)
        session.flush()
        ids[i] = t.id
        session.execute(theme_items.insert(), [{"theme_id": t.id, "reel_id": r} for r in sorted(p["members"])])
    session.flush()
    return len(plan)


def _fallback_name(members: set[int], by_id: dict[int, Reel]) -> dict:
    tags = collections.Counter(t for r in members for t in (by_id[r].tags or []))
    top = [t for t, _ in tags.most_common(2)]
    return {"name": " & ".join(top).capitalize() if top else "Untitled theme", "description": None}


# ---------- when to rebuild ----------

def themes_due(session: Session, user_id: int) -> bool:
    """No themes yet (with enough saves to have some), or REBUILD_AFTER_NEW saves processed since the last build."""
    from app.vaults import resolve_scope, visible

    sc = resolve_scope(session, user_id)
    last = session.scalar(select(Theme.created_at).where(Theme.user_id == user_id).order_by(Theme.created_at.desc()).limit(1))
    q = select(Reel.id).where(Reel.status == "ready", visible(sc))
    if last is None:
        return len(session.scalars(q.limit(MIN_THEME * 2)).all()) >= MIN_THEME * 2
    return len(session.scalars(q.where(Reel.processed_at > last).limit(REBUILD_AFTER_NEW)).all()) >= REBUILD_AFTER_NEW


def themes_kind(user_id: int) -> str:
    return f"build_themes@{user_id}"


def build_themes(session: Session, user_id: int | None, deps) -> int:
    """The job: tidy near-duplicate tags (they feed the graph), then recompute the user's themes."""
    from app.vaults import instance_owner_id

    uid = user_id or instance_owner_id(session)
    merger, namer = getattr(deps, "tag_merger", None), getattr(deps, "namer", None)
    if merger is not None and getattr(deps, "embedder", None) is not None:
        try:
            from app.tag_tidy import tidy_tags

            tidy_tags(session, deps.embedder, merger)
            session.commit()
        except Exception:  # noqa: BLE001 — themes still work with untidy tags
            log.exception("tag tidy-up failed")
            session.rollback()
    return rebuild_themes(session, uid, namer)


def enqueue_due_themes(session: Session) -> None:
    from app import jobs
    from app.models import User

    for uid in session.scalars(select(User.id).where(User.disabled_at.is_(None))):
        if themes_due(session, uid):
            jobs.enqueue(session, None, kind=themes_kind(uid))
