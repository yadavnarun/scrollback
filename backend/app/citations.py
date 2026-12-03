"""Citations to library items in stored AI writing (topic syntheses, weekly digests, creator analyses, Ask answers).

They are snapshots ({n, reel_id, title, …}) taken when the text was written, so an item deleted later would leave a
citation that 404s. Two defences:
- `live_citations`: every read endpoint drops citations whose item no longer exists (the [n] marker in the text
  then has no matching citation; clients render such a marker as plain text);
- `after_reel_deleted`: deleting an item re-writes the topic syntheses and digests that cited it (a job each), or
  clears them when nothing is left to write about.
"""
import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import jobs
from app.models import Digest, Reel, Topic

log = logging.getLogger("reel.citations")


def live_citations(session: Session, citations: list | None) -> list:
    cites = [c for c in (citations or []) if isinstance(c, dict)]
    ids = {c.get("reel_id") for c in cites if c.get("reel_id") is not None}
    if not ids:
        return cites
    alive = set(session.scalars(select(Reel.id).where(Reel.id.in_(ids))))
    return [c for c in cites if c.get("reel_id") is None or c.get("reel_id") in alive]


def citing(session: Session, reel_id: int) -> tuple[list[int], list[date]]:
    """Topics (ids) and digests (week starts) whose stored text cites this item."""
    probe = [{"reel_id": reel_id}]
    topics = list(session.scalars(select(Topic.id).where(Topic.synthesis_citations.contains(probe))))
    weeks = list(session.scalars(select(Digest.week_start).where(Digest.citations.contains(probe))))
    return topics, weeks


def after_reel_deleted(session: Session, topic_ids: list[int], weeks: list[date]) -> None:
    """Call after the item is deleted (flushed): rebuild what cited it, or clear what has nothing left."""
    from app.digest import _week_items
    from app.synthesis import _ready_count

    for tid in dict.fromkeys(topic_ids):
        t = session.get(Topic, tid)
        if t is None or not t.synthesis:
            continue
        if _ready_count(session, tid):
            jobs.enqueue(session, None, kind=f"synthesize_topic:{tid}")
        else:
            t.synthesis, t.synthesis_citations, t.synthesis_item_count, t.synthesis_at = None, None, 0, None
    for week in dict.fromkeys(weeks):
        if _week_items(session, week):
            jobs.enqueue(session, None, kind=f"digest:{week.isoformat()}")
        elif (d := session.scalar(select(Digest).where(Digest.week_start == week))) is not None:
            session.delete(d)
    if topic_ids or weeks:
        log.info("item deleted: rewriting topics %s and digests %s that cited it", list(topic_ids),
                 [w.isoformat() for w in weeks])
