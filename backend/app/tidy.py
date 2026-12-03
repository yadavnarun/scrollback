"""Weekly library tidy-up: suggest topic merges so the topic list stays a short set of shelves."""
from datetime import datetime, timedelta, timezone
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import jobs
from app.models import Topic, TopicSuggestion, reel_topics

MIN_TOPICS = 6
EVERY = timedelta(days=7)


class MergeSuggester(Protocol):
    def suggest(self, topics: list[dict]) -> list[dict]: ...


class LLMSuggester:
    SCHEMA = {"type": "object", "additionalProperties": False, "required": ["merges"], "properties": {"merges": {
        "type": "array", "items": {"type": "object", "additionalProperties": False, "required": ["from", "into", "reason"],
                                   "properties": {"from": {"type": "string"}, "into": {"type": "string"},
                                                  "reason": {"type": "string"}}}}}}

    def __init__(self, model: str | None = None):
        self.model = model  # None = the provider's model for the "fast" task

    def suggest(self, topics: list[dict]) -> list[dict]:
        from app.ai import structured

        listing = "\n".join(f"- {t['name']} ({t['count']} saved){': ' + t['description'] if t.get('description') else ''}"
                             for t in topics)
        prompt = ("These are the topics (shelves) in a personal knowledge library. Suggest merges ONLY where two topics are "
                  "clearly the same shelf or one is a narrow slice of another. Merge the smaller into the larger. "
                  "Use exact names. Return an empty list if nothing clearly belongs together.\n\n" + listing)
        data = structured(prompt, self.SCHEMA, task="fast", model=self.model,
                          system="You keep a personal library's topics tidy.", timeout=120)
        return data.get("merges", [])


def _topic_rows(session: Session) -> list[tuple[Topic, int]]:
    return session.execute(select(Topic, func.count(reel_topics.c.reel_id))
                           .outerjoin(reel_topics, reel_topics.c.topic_id == Topic.id).group_by(Topic.id)).all()


def suggest_merges(session: Session, suggester: MergeSuggester) -> int:
    rows = _topic_rows(session)
    by_name = {t.name.lower(): t for t, _ in rows}
    pending = {(s.from_id, s.into_id) for s in session.scalars(
        select(TopicSuggestion).where(TopicSuggestion.status.in_(("pending", "dismissed"))))}
    out = suggester.suggest([{"name": t.name, "description": t.description, "count": n} for t, n in rows])
    created = 0
    for m in out:
        a, b = by_name.get(str(m.get("from", "")).lower()), by_name.get(str(m.get("into", "")).lower())
        if not a or not b or a.id == b.id or (a.id, b.id) in pending:
            continue
        session.add(TopicSuggestion(from_id=a.id, into_id=b.id, reason=str(m.get("reason", ""))[:300]))
        pending.add((a.id, b.id))
        created += 1
    session.add(TopicSuggestion(status="run", reason=f"{created} suggestions"))
    session.flush()
    return created


def maintenance_due(session: Session) -> bool:
    if len(_topic_rows(session)) < MIN_TOPICS:
        return False
    last = session.scalar(select(func.max(TopicSuggestion.created_at)).where(TopicSuggestion.status == "run"))
    return last is None or last < datetime.now(timezone.utc) - EVERY


def enqueue_maintenance(session: Session) -> None:
    if maintenance_due(session):
        jobs.enqueue(session, None, kind="suggest_merges")
        session.commit()
    try:  # self-learning: rebuild the owner profile when enough has changed (at most every 6 h)
        from app.profile import enqueue_profile_if_due

        enqueue_profile_if_due(session)
    except Exception:  # noqa: BLE001 — maintenance must keep going
        session.rollback()
        import logging

        logging.getLogger("reel.profile").exception("profile rebuild check failed")
