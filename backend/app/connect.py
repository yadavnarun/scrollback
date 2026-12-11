"""Connections: how a new save relates to the closest things already saved (one fast-model call per save, through the configured AI provider)."""
import logging
from typing import Protocol

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Reel, ReelLink

log = logging.getLogger("reel.connect")
MAX_NEIGHBOURS = 5
KINDS = ("same_idea", "example_of", "builds_on", "contradicts", "same_subject", "related")
_KIND_WORDS = (("contradict", "contradicts"), ("contrast", "contradicts"), ("opposite", "contradicts"),
               ("example", "example_of"), ("case of", "example_of"), ("builds on", "builds_on"), ("extends", "builds_on"),
               ("next step", "builds_on"), ("same idea", "same_idea"), ("same principle", "same_idea"),
               ("same subject", "same_subject"), ("same topic", "same_subject"), ("same creator", "same_subject"),
               ("both", "same_subject"))


def link_kind(link) -> str:
    """The link's kind; for links made before kinds existed, read it off the explanation."""
    if getattr(link, "kind", None) in KINDS:
        return link.kind
    low = (link.reason or "").lower()
    return next((k for w, k in _KIND_WORDS if w in low), "related")
MAX_DISTANCE = 0.6


def neighbours(session: Session, reel_id: int, limit: int = 5, max_distance: float = 0.75) -> list[tuple[int, float]]:
    rows = session.execute(text("""
        WITH me AS (SELECT embedding FROM chunks WHERE reel_id = :id AND kind = 'summary' LIMIT 1)
        SELECT c.reel_id, min(c.embedding <=> (SELECT embedding FROM me)) AS d
        FROM chunks c JOIN reels r ON r.id = c.reel_id AND r.status = 'ready'
        WHERE c.reel_id <> :id AND c.kind IN ('summary', 'insight') AND (SELECT embedding FROM me) IS NOT NULL
        GROUP BY c.reel_id ORDER BY d LIMIT :lim"""), {"id": reel_id, "lim": limit}).all()
    return [(r.reel_id, r.d) for r in rows if r.d <= max_distance]


class Linker(Protocol):
    def explain(self, item: dict, neighbours: list[dict]) -> dict[int, "str | tuple[str, str | None]"]: ...


class LLMLinker:
    SCHEMA = {"type": "object", "additionalProperties": False, "required": ["links"], "properties": {"links": {
        "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["id", "kind", "reason"],
                                   "properties": {"id": {"type": "integer"}, "kind": {"type": "string", "enum": list(KINDS)},
                                                  "reason": {"type": "string"}}}}}}

    def __init__(self, model: str | None = None):
        self.model = model  # None = the provider's model for the "fast" task

    def explain(self, item, neighbours):
        from app.ai import structured

        from app.prompts import render

        prompt = render("connect", item=item, neighbours=neighbours)
        data = structured(prompt, self.SCHEMA, task="fast", model=self.model, system=render("connect_system"), timeout=90)
        return {int(x["id"]): (x["reason"].strip(), x.get("kind") if x.get("kind") in KINDS else None)
                for x in data.get("links", []) if x.get("reason", "").strip()}


def _brief(r: Reel) -> dict:
    return {"id": r.id, "title": r.title or r.source_title or "Untitled", "summary": (r.summary or "")[:400]}


def connect_step(session: Session, reel: Reel, linker: Linker) -> None:
    near = neighbours(session, reel.id, MAX_NEIGHBOURS, get_settings().connect_max_distance)
    # saves that mention the same Deeper node are worth asking about even when their wording differs
    have = {i for i, _ in near}
    for other in _shared_node_saves(session, reel.id):
        if other not in have and len(near) < MAX_NEIGHBOURS + 2:
            near.append((other, get_settings().connect_max_distance))
            have.add(other)
    session.execute(delete(ReelLink).where(ReelLink.reel_id == reel.id))
    if not near:
        session.flush()
        return
    others = {r.id: r for r in session.scalars(select(Reel).where(Reel.id.in_([i for i, _ in near])))}
    reasons = linker.explain(_brief(reel), [_brief(others[i]) for i, _ in near if i in others])
    for other_id, dist in near:
        got = reasons.get(other_id)
        if not got:
            continue
        reason, kind = got if isinstance(got, tuple) else (got, None)  # plugins may still return a bare reason
        session.add(ReelLink(reel_id=reel.id, other_id=other_id, reason=reason[:200], score=1 - dist, kind=kind))
    session.flush()


def _shared_node_saves(session: Session, reel_id: int, limit: int = 4) -> list[int]:
    rows = session.execute(text("""
        SELECT b.reel_id, count(*) AS n FROM reel_nodes a JOIN reel_nodes b ON b.node_id = a.node_id AND b.reel_id <> a.reel_id
        JOIN reels r ON r.id = b.reel_id AND r.status = 'ready'
        WHERE a.reel_id = :id GROUP BY b.reel_id ORDER BY n DESC, b.reel_id LIMIT :lim"""), {"id": reel_id, "lim": limit}).all()
    return [r.reel_id for r in rows]
