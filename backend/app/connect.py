"""Connections: how a new save relates to the closest things already saved (one fast-model call per save, through the configured AI provider)."""
import logging
from typing import Protocol

from sqlalchemy import delete, select, text
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import Reel, ReelLink

log = logging.getLogger("reel.connect")
MAX_NEIGHBOURS = 3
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
    def explain(self, item: dict, neighbours: list[dict]) -> dict[int, str]: ...


class LLMLinker:
    SCHEMA = {"type": "object", "additionalProperties": False, "required": ["links"], "properties": {"links": {
        "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["id", "reason"],
                                   "properties": {"id": {"type": "integer"}, "reason": {"type": "string"}}}}}}

    def __init__(self, model: str | None = None):
        self.model = model  # None = the provider's model for the "fast" task

    def explain(self, item, neighbours):
        from app.ai import structured

        def fmt(d):
            return f"[{d['id']}] {d['title']}: {d['summary']}"
        prompt = ("A new item was saved to a personal library. For each earlier item below, say in at most 15 words how it "
                  "connects to the new one (e.g. same idea, a concrete example of it, contradicts it, builds on it). "
                  "Leave out any that aren't meaningfully connected.\n\nNEW: " + fmt(item) +
                  "\n\nEARLIER:\n" + "\n".join(fmt(n) for n in neighbours))
        data = structured(prompt, self.SCHEMA, task="fast", model=self.model,
                          system="You connect ideas in a personal library.", timeout=90)
        return {int(x["id"]): x["reason"].strip() for x in data.get("links", []) if x.get("reason", "").strip()}


def _brief(r: Reel) -> dict:
    return {"id": r.id, "title": r.title or r.source_title or "Untitled", "summary": (r.summary or "")[:400]}


def connect_step(session: Session, reel: Reel, linker: Linker) -> None:
    near = neighbours(session, reel.id, MAX_NEIGHBOURS, get_settings().connect_max_distance)
    session.execute(delete(ReelLink).where(ReelLink.reel_id == reel.id))
    if not near:
        session.flush()
        return
    others = {r.id: r for r in session.scalars(select(Reel).where(Reel.id.in_([i for i, _ in near])))}
    reasons = linker.explain(_brief(reel), [_brief(others[i]) for i, _ in near if i in others])
    for other_id, dist in near:
        if reasons.get(other_id):
            session.add(ReelLink(reel_id=reel.id, other_id=other_id, reason=reasons[other_id][:200], score=1 - dist))
    session.flush()
