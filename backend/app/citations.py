"""Citations to library items in stored AI writing (topic syntheses, weekly digests, creator analyses, Ask answers).

They are snapshots ({n, reel_id, title, …}) taken when the text was written, so an item deleted (or taken out of a
vault) later would leave a citation that 404s. Two defences:
- `live_citations`: every read endpoint drops citations whose item no longer exists or that the reader can't see
  (the [n] marker in the text then has no matching citation; clients render such a marker as plain text);
- `after_reel_removed`: deleting an item, or removing it from a vault, re-writes the topic syntheses and digests of
  the affected vaults that cited it (a job each), or clears them when nothing is left to write about.
"""
import logging
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from app import jobs
from app.models import Digest, Reel, TopicSynthesis

log = logging.getLogger("reel.citations")


def live_citations(session: Session, citations: list | None, scope=None) -> list:
    """Citations whose item still exists (and, with a `scope`, that the reader can see)."""
    cites = [c for c in (citations or []) if isinstance(c, dict)]
    ids = {c.get("reel_id") for c in cites if c.get("reel_id") is not None}
    if not ids:
        return cites
    q = select(Reel.id).where(Reel.id.in_(ids))
    if scope is not None:
        from app.vaults import visible

        q = q.where(visible(scope))
    alive = set(session.scalars(q))
    return [c for c in cites if c.get("reel_id") is None or c.get("reel_id") in alive]


def citing(session: Session, reel_id: int, vault_ids: list[int] | None = None
           ) -> tuple[list[tuple[int, int]], list[tuple[int, date]]]:
    """(topic_id, vault_id) syntheses and (vault_id, week_start) digests whose stored text cites this item —
    in `vault_ids` only, when given."""
    probe = [{"reel_id": reel_id}]
    tq = select(TopicSynthesis.topic_id, TopicSynthesis.vault_id).where(TopicSynthesis.citations.contains(probe))
    dq = select(Digest.vault_id, Digest.week_start).where(Digest.citations.contains(probe))
    if vault_ids is not None:
        tq = tq.where(TopicSynthesis.vault_id.in_(vault_ids or [-1]))
        dq = dq.where(Digest.vault_id.in_(vault_ids or [-1]))
    return [tuple(r) for r in session.execute(tq).all()], [tuple(r) for r in session.execute(dq).all()]


def after_reel_removed(session: Session, topics: list[tuple[int, int]], weeks: list[tuple[int, date]]) -> None:
    """Call after the item is deleted / taken out of the vaults (flushed): rebuild what cited it, or clear what has
    nothing left."""
    from app.digest import _week_items, digest_kind
    from app.synthesis import _ready_count, synthesis_kind

    for tid, vid in dict.fromkeys(topics):
        if _ready_count(session, tid, vid):
            jobs.enqueue(session, None, kind=synthesis_kind(tid, vid))
        elif (ts := session.get(TopicSynthesis, (tid, vid))) is not None:
            session.delete(ts)
    for vid, week in dict.fromkeys(weeks):
        if _week_items(session, week, vid):
            jobs.enqueue(session, None, kind=digest_kind(week, vid))
        elif (d := session.scalar(select(Digest).where(Digest.week_start == week, Digest.vault_id == vid))) is not None:
            session.delete(d)
    if topics or weeks:
        log.info("item removed: rewriting syntheses %s and digests %s that cited it", list(topics),
                 [(v, w.isoformat()) for v, w in weeks])


# kept for callers written before vaults
after_reel_deleted = after_reel_removed
