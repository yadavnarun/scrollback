"""User profiles: what Scrollback has learned about each user from their library and their behaviour.

One profile per user (`profile.user_id`); every function takes `user_id` (None = the instance owner, as before
members existed). The evidence is the user's own: items they can see, their signals, their collections.

`build_profile` summarises library counts + behaviour signals into a short Markdown profile and a compact
`prompt_context` (≤ 900 chars) that the understand and Ask prompts use as background on who the owner is.
The owner can edit the profile; their edit wins (its condensed form becomes the prompt context) and automatic
rebuilds leave it alone until they reset to the learned version."""
import logging
import re
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import jobs
from app.models import Collection, Event, Insight, Job, Profile, Reel, ReelCollection, Topic, reel_topics

log = logging.getLogger("reel.profile")

MAX_CONTEXT = 900
NEUTRAL = ("Not much is known about the owner yet. Keep suggestions general, concrete and practical; don't assume "
           "a particular job or hobby.")
REBUILD_EVERY = timedelta(hours=6)
MIN_ITEMS_FIRST = 5      # first profile once there's something to learn from
NEW_SIGNALS = 15
NEW_ITEMS = 10
JOB_BUILD = "build_profile"
JOB_CONDENSE = "build_profile:condense"


# ---------- reading the profile ----------

def _uid(session: Session, user_id: int | None) -> int | None:
    if user_id is not None:
        return user_id
    from app.vaults import instance_owner_id

    return instance_owner_id(session)


def profile_kind(user_id: int | None, condense: bool = False) -> str:
    """The job kind that (re)builds this user's profile."""
    return (JOB_CONDENSE if condense else JOB_BUILD) + (f"@{user_id}" if user_id is not None else "")


def get_profile(session: Session, user_id: int | None = None) -> Profile | None:
    uid = _uid(session, user_id)
    return session.get(Profile, uid) if uid is not None else None


def owner_context(session: Session, user_id: int | None = None) -> str:
    """Background on the user for prompts; a neutral line when nothing is known. Never raises."""
    try:
        with session.begin_nested():  # a failure here must not abort the caller's transaction
            p = get_profile(session, user_id)
            text = (p.prompt_context or "").strip() if p else ""
    except Exception:  # noqa: BLE001
        log.exception("couldn't read the owner profile")
        text = ""
    return text[:MAX_CONTEXT] if text else NEUTRAL


# ---------- gathering evidence ----------

ENGAGE_WEIGHT = {"recall_on": 60, "recall_off": -40, "practice_planned": 50, "practice_done": 80,
                 "practice_dropped": -10, "note_added": 50, "source_open": 20, "item_open": 5, "collections_set": 15,
                 "topics_changed": 10, "search_click": 15}


def _title(r: Reel) -> str:
    return (r.title or r.source_title or f"item {r.id}")[:120]


def gather_inputs(session: Session, now: datetime | None = None, user_id: int | None = None) -> dict:
    """Everything the profile writer sees: the user's library shape + what they did. Plain data, small."""
    from app.vaults import resolve_scope, visible

    now = now or datetime.now(timezone.utc)
    uid = _uid(session, user_id)
    mine = visible(resolve_scope(session, uid))
    ready = select(Reel.id).where(Reel.status == "ready", mine)
    total = session.scalar(select(func.count()).select_from(ready.subquery())) or 0
    kinds = dict(session.execute(select(Reel.kind, func.count()).where(Reel.status == "ready", mine)
                                 .group_by(Reel.kind)).all())
    topics = session.execute(select(Topic.name, func.count(reel_topics.c.reel_id)).join(reel_topics)
                             .join(Reel, Reel.id == reel_topics.c.reel_id).where(mine)
                             .group_by(Topic.id).order_by(func.count(reel_topics.c.reel_id).desc()).limit(15)).all()
    tag_rows = session.execute(select(func.unnest(Reel.tags).label("t")).where(Reel.status == "ready", mine)
                               ).scalars().all()
    tags = Counter(t for t in tag_rows if t).most_common(25)
    colls = session.execute(select(Collection.name, func.count(ReelCollection.reel_id))
                            .outerjoin(ReelCollection, (ReelCollection.collection_id == Collection.id)
                                       & (ReelCollection.source == "user"))
                            .where(Collection.user_id == uid)
                            .group_by(Collection.id).order_by(Collection.position)).all()
    recent_titles = session.scalars(select(Reel.title).where(Reel.status == "ready", Reel.title.is_not(None), mine)
                                    .order_by(Reel.created_at.desc(), Reel.id.desc()).limit(12)).all()

    events = session.scalars(select(Event).where(Event.user_id == uid, Event.created_at >= now - timedelta(days=180))
                             .order_by(Event.created_at.desc()).limit(3000)).all()
    score: dict[int, float] = defaultdict(float)
    why: dict[int, Counter] = defaultdict(Counter)
    grades: Counter = Counter()
    starred, acted, skipped, searches, asks, corrections = [], [], [], [], [], []
    accepted = dropped = 0
    for e in events:
        d = e.data or {}
        if d.get("sample"):  # the sample library's made-up Recall history says nothing about you
            continue
        if e.reel_id:
            if e.kind == "item_dwell":
                secs = min(float(d.get("seconds") or 0), 600)
                score[e.reel_id] += secs / 6
                why[e.reel_id]["read"] += 1 if secs >= 30 else 0
            elif e.kind == "recall_grade":
                g = d.get("grade")
                grades[g] += 1
                score[e.reel_id] += {"good": 15, "fuzzy": 8, "forgot": 3}.get(g, 0)
            else:
                score[e.reel_id] += ENGAGE_WEIGHT.get(e.kind, 0)
            why[e.reel_id][e.kind] += 1
        if e.kind == "recall_on" and d.get("text") and len(starred) < 15:
            starred.append(d["text"][:200])
        elif e.kind in ("practice_planned", "practice_done") and d.get("text") and len(acted) < 12:
            acted.append(f"{'did' if e.kind == 'practice_done' else 'planned'}: {d['text'][:200]}")
        elif e.kind == "insight_feedback" and d.get("value") == "not_useful" and d.get("text") and len(skipped) < 20:
            skipped.append(d["text"][:200])
        elif e.kind == "search_click" and d.get("q") and len(searches) < 25:
            searches.append(str(d["q"])[:100])
        elif e.kind == "ask" and d.get("q") and len(asks) < 15:
            asks.append(str(d["q"])[:200])
        elif e.kind == "topics_changed" and len(corrections) < 15:
            corrections.append(f"topics {d.get('from')} → {d.get('to')}")
        elif e.kind == "collections_set":
            accepted += len(d.get("accepted") or [])
            dropped += len(d.get("dropped") or [])
            if d.get("dropped") and len(corrections) < 15:
                corrections.append(f"rejected collection suggestion {d['dropped']} (kept {d.get('to')})")
    # Points marked not useful that are still on the item (feedback column) — covers anything older than the window.
    for t in session.scalars(select(Insight.text).join(Reel).where(Insight.feedback == "not_useful", mine).limit(40)):
        if t[:200] not in skipped and len(skipped) < 20:
            skipped.append(t[:200])

    top_ids = [rid for rid, s in sorted(score.items(), key=lambda kv: -kv[1]) if s > 0][:15]
    reels = {r.id: r for r in session.scalars(select(Reel).where(Reel.id.in_(top_ids or [-1]), mine))}
    engaged = []
    for rid in top_ids:
        if rid in reels:
            r = reels[rid]
            signals = ", ".join(f"{k}×{n}" for k, n in why[rid].most_common(4) if n)
            engaged.append(f"{_title(r)} [{', '.join(t.name for t in r.topics) or 'no topic'}] ({signals})")
    return {
        "items": total, "kinds": kinds, "topics": [(n, c) for n, c in topics], "tags": tags,
        "collections": [(n, c) for n, c in colls], "recent_titles": list(recent_titles),
        "engaged": engaged, "starred": starred, "acted": acted, "not_useful": skipped,
        "searches": list(dict.fromkeys(searches)), "asks": list(dict.fromkeys(asks)), "corrections": corrections,
        "recall": dict(grades), "collection_suggestions": {"accepted": accepted, "dropped": dropped},
        "signals": len(events),
    }


def render_inputs(i: dict) -> str:
    """The evidence as compact plain text for the writer."""
    lines = [f"Library: {i['items']} saved items ("
             + ", ".join(f"{k} {n}" for k, n in sorted(i["kinds"].items(), key=lambda kv: -kv[1])) + ")"]
    sec = lambda title, rows: lines.append(f"\n{title}:\n" + "\n".join(f"- {r}" for r in rows)) if rows else None  # noqa: E731
    sec("Topics (items on each shelf)", [f"{n} ({c})" for n, c in i["topics"]])
    sec("Most-used tags", [", ".join(f"{t} ({c})" for t, c in i["tags"])] if i["tags"] else [])
    sec("Their own collections (items they filed)", [f"{n} ({c})" for n, c in i["collections"]])
    sec("Recently saved", i["recent_titles"])
    sec("Most-engaged items (read long, starred, practised, revisited; signal counts in brackets)", i["engaged"])
    sec("Key points they starred to remember", i["starred"])
    sec("Tactics they planned or did", i["acted"])
    sec("Key points they marked NOT useful", i["not_useful"])
    sec("Recent searches", i["searches"])
    sec("Questions they asked their library", i["asks"])
    sec("Corrections they made to the AI's filing", i["corrections"])
    if i["recall"]:
        lines.append(f"\nRecall answers: {i['recall']}")
    cs = i["collection_suggestions"]
    if cs["accepted"] or cs["dropped"]:
        lines.append(f"Collection suggestions: {cs['accepted']} kept, {cs['dropped']} rejected")
    lines.append(f"\nBehaviour signals in the last 180 days: {i['signals']}")
    return "\n".join(lines)


# ---------- writing ----------

class ProfileWriter(Protocol):
    def write(self, evidence: str) -> dict: ...          # {"markdown": str, "prompt_context": str}
    def condense(self, markdown: str) -> str: ...        # owner-edited profile → prompt context


# Prompts: app/prompts/profile_*.j2 (overridable with prompts.dir).


class LLMProfileWriter:
    SCHEMA = {"type": "object", "additionalProperties": False, "required": ["markdown", "prompt_context"],
              "properties": {"markdown": {"type": "string"}, "prompt_context": {"type": "string"}}}
    CONDENSE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["prompt_context"],
                       "properties": {"prompt_context": {"type": "string"}}}

    def __init__(self, model: str | None = None, fast_model: str | None = None):
        self.model, self.fast_model = model, fast_model  # None = the provider's "ask" / "fast" models

    def write(self, evidence: str) -> dict:
        from app.ai import structured

        from app.prompts import render

        return structured(render("profile_write", evidence=evidence), self.SCHEMA, task="ask", model=self.model,
                          system=render("profile_system"), timeout=180)

    def condense(self, markdown: str) -> str:
        from app.ai import structured

        from app.prompts import render

        prompt = render("profile_condense", profile=markdown)
        data = structured(prompt, self.CONDENSE_SCHEMA, task="fast", model=self.fast_model, system=render("profile_system"),
                          timeout=90)
        return str(data.get("prompt_context", ""))


def clip_context(text: str, limit: int = MAX_CONTEXT) -> str:
    """Plain, single-paragraph text of at most `limit` chars, cut at a sentence end where possible."""
    t = re.sub(r"[#*_`>]+", "", text or "")
    t = re.sub(r"^\s*[-•]\s*", "", t, flags=re.M)
    t = " ".join(t.split())
    if len(t) <= limit:
        return t
    cut = t[:limit]
    end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:end + 1] if end > limit * 0.5 else cut[:limit - 1].rstrip() + "…"


def _row(session: Session, user_id: int | None = None) -> Profile:
    uid = _uid(session, user_id)
    p = session.get(Profile, uid)
    if p is None:
        p = Profile(user_id=uid)
        session.add(p)
        session.flush()
    return p


def _counts(session: Session, user_id: int | None = None) -> tuple[int, int]:
    from app.vaults import resolve_scope, visible

    uid = _uid(session, user_id)
    signals = session.scalar(select(func.count()).select_from(Event).where(Event.user_id == uid)) or 0
    items = session.scalar(select(func.count()).select_from(Reel).where(
        Reel.status == "ready", visible(resolve_scope(session, uid)))) or 0
    return signals, items


def build_profile(session: Session, writer: ProfileWriter, now: datetime | None = None,
                  user_id: int | None = None) -> Profile:
    """(Re)learn the user's profile. Updates the learned text; their own edit, if any, keeps driving prompts."""
    now = now or datetime.now(timezone.utc)
    uid = _uid(session, user_id)
    evidence = render_inputs(gather_inputs(session, now, uid))
    out = writer.write(evidence)
    markdown = str(out.get("markdown") or "").strip()
    context = clip_context(str(out.get("prompt_context") or "")) or clip_context(markdown)
    if not markdown:
        raise ValueError("profile writer returned an empty profile")
    p = _row(session, uid)
    p.markdown, p.learned_context = markdown[:8000], context
    if not p.owner_edited_markdown:
        p.prompt_context = context
    p.built_at = now
    p.signals_count, p.items_count = _counts(session, uid)
    session.flush()
    return p


def condense_owner_edit(session: Session, writer: ProfileWriter, user_id: int | None = None) -> Profile | None:
    p = get_profile(session, user_id)
    if p is None or not p.owner_edited_markdown:
        return p
    p.prompt_context = clip_context(writer.condense(p.owner_edited_markdown)) or clip_context(p.owner_edited_markdown)
    session.flush()
    return p


def set_owner_edit(session: Session, markdown: str | None, now: datetime | None = None,
                   user_id: int | None = None) -> Profile:
    """The user's own edit (or reset when empty). The quick local condense applies immediately; a fast-model pass
    refines it."""
    p = _row(session, user_id)
    md = (markdown or "").strip()
    if md:
        p.owner_edited_markdown, p.edited_at = md[:8000], now or datetime.now(timezone.utc)
        p.prompt_context = clip_context(md)
        jobs.enqueue(session, None, kind=profile_kind(p.user_id, condense=True))
    else:
        p.owner_edited_markdown, p.edited_at = None, None
        p.prompt_context = p.learned_context or ""
    session.flush()
    return p


def run_profile_job(session: Session, kind: str, writer: ProfileWriter | None = None) -> None:
    """Jobs build_profile[:condense][@<user id>] (no user = the instance owner)."""
    writer = writer or LLMProfileWriter()
    name, _, uid = kind.partition("@")
    user_id = int(uid) if uid else None
    if name == JOB_CONDENSE:
        condense_owner_edit(session, writer, user_id)
    else:
        build_profile(session, writer, user_id=user_id)


# ---------- when to rebuild ----------

def rebuild_due(session: Session, now: datetime | None = None, user_id: int | None = None) -> bool:
    now = now or datetime.now(timezone.utc)
    p = get_profile(session, user_id)
    signals, items = _counts(session, user_id)
    if p is None or p.built_at is None:
        return items >= MIN_ITEMS_FIRST
    if p.owner_edited_markdown:  # the user's words win; automatic rebuilds wait until they reset
        return False
    if p.built_at > now - REBUILD_EVERY:
        return False
    return signals - (p.signals_count or 0) >= NEW_SIGNALS or items - (p.items_count or 0) >= NEW_ITEMS


def enqueue_profile_if_due(session: Session, now: datetime | None = None) -> bool:
    """Called from the main worker's idle maintenance (via app.tidy.enqueue_maintenance): every active user."""
    from app.models import User

    queued = False
    for uid in session.scalars(select(User.id).where(User.disabled_at.is_(None)).order_by(User.id)).all():
        if rebuild_due(session, now, uid):
            jobs.enqueue(session, None, kind=profile_kind(uid))
            queued = True
    if queued:
        session.commit()
    return queued


def rebuild_pending(session: Session, user_id: int | None = None) -> bool:
    uid = _uid(session, user_id)
    kinds = (JOB_BUILD, JOB_CONDENSE, profile_kind(uid), profile_kind(uid, condense=True))
    return bool(session.scalar(select(func.count()).select_from(Job).where(
        Job.kind.in_(kinds), Job.status.in_(("pending", "running")))))
