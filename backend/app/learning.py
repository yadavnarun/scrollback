"""Self-learning signals: record what each user does (stars, grades, dwell, searches…) without ever asking.

Recording must never break the action it describes, so `record` swallows its own errors (it uses a savepoint)."""
import json
import logging

from sqlalchemy.orm import Session

from app.models import Event

log = logging.getLogger("reel.learning")

# Signals recorded server-side, where the action already hits the API.
SERVER_KINDS = {
    "recall_on", "recall_off", "recall_grade",            # insight starred/unstarred, recall answers
    "practice_planned", "practice_done", "practice_dropped", "practice_later",
    "topics_changed", "collections_set", "note_added", "insight_feedback",
}
# Signals the app sends from the phone (POST /api/events).
CLIENT_KINDS = {"item_open", "item_dwell", "source_open", "search_click", "ask"}
KINDS = SERVER_KINDS | CLIENT_KINDS

MAX_DATA_CHARS = 2000
MAX_STR = 500


def _clean(data: dict | None) -> dict:
    """Keep the payload small and JSON-safe: short strings, flat-ish values, capped total size."""
    out: dict = {}
    for k, v in (data or {}).items():
        k = str(k)[:40]
        if isinstance(v, str):
            v = v[:MAX_STR]
        elif isinstance(v, (list, tuple)):
            v = [x[:MAX_STR] if isinstance(x, str) else x for x in list(v)[:30]]
        elif not (v is None or isinstance(v, (bool, int, float, dict))):
            v = str(v)[:MAX_STR]
        out[k] = v
    try:
        if len(json.dumps(out, default=str)) > MAX_DATA_CHARS:
            out = {k: v for k, v in out.items() if not isinstance(v, (dict, list))}
            if len(json.dumps(out, default=str)) > MAX_DATA_CHARS:
                out = {"truncated": True}
    except (TypeError, ValueError):
        out = {}
    return out


def record(session: Session, kind: str, *, user_id: int | None = None, reel_id: int | None = None,
           insight_id: int | None = None, **data) -> Event | None:
    """Add one of `user_id`'s signals to the session (committed with the caller's transaction). Never raises.
    `user_id` None = the instance owner (callers written before members existed)."""
    if kind not in KINDS:
        log.warning("unknown learning signal %r ignored", kind)
        return None
    try:
        if user_id is None:
            from app.vaults import instance_owner_id

            user_id = instance_owner_id(session)
        with session.begin_nested():
            ev = Event(kind=kind, user_id=user_id, reel_id=reel_id, insight_id=insight_id, data=_clean(data))
            session.add(ev)
        return ev
    except Exception:  # noqa: BLE001 — learning is a side effect; the owner's action must still succeed
        log.exception("couldn't record %s", kind)
        return None


def collection_outcome(session: Session, reel, ids: set[int], user_id: int) -> dict:
    """For a collections change: which AI suggestions the user kept vs dropped, and what they added/removed
    (only that user's collections count)."""
    from sqlalchemy import select

    from app.models import Collection

    links = [l for l in reel.collection_links if l.collection.user_id == user_id]
    names = dict(session.execute(select(Collection.id, Collection.name)
                                 .where(Collection.id.in_(set(ids) | {l.collection_id for l in links}))).all())
    ai = {l.collection_id for l in links if l.source == "ai"}
    auto = {l.collection_id for l in links if l.source == "auto"}
    mine = {l.collection_id for l in links if l.source == "user"}
    n = lambda xs: sorted(names.get(i, str(i)) for i in xs)  # noqa: E731
    return {"accepted": n(ai & ids), "dropped": n(ai - ids), "added": n(ids - ai - mine - auto), "removed": n(mine - ids),
            "auto_removed": n(auto - ids), "to": n(ids)}
