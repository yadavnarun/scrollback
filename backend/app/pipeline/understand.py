import re
from pathlib import Path
from typing import Protocol

from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.ai import structured
from app.models import Collection, Insight, Reel, ReelCollection, Topic, reel_topics
from datetime import datetime, timedelta, timezone

from app.models import Practice, ReviewCard
from app.review import auto_recall, ensure_card

CARRY_OVER_SIMILARITY = 0.60  # at/above this, a re-written insight is the same point (it keeps its card/history)
_NUM = re.compile(r"\d+(?:[.,]\d+)?")
_STOP = frozenset("a an the of to in on at for by with as is are be it its this that and or so than then can you your "
                  "from into about not no".split())


def _stems(text: str) -> str:
    from rapidfuzz import utils

    return " ".join(w[:5] for w in utils.default_process(text or "").split() if w not in _STOP)


def carry_similarity(a: str, b: str) -> float:
    """0-1: how likely two insights from successive `understand` runs are the same point, reworded.

    RapidFuzz `token_set_ratio` over content words (stopwords dropped) cut to 5-letter stems, so word order, extra
    detail and inflection ("discounts"/"discount", "avoiding"/"avoid") don't matter; scaled by 0.75 when both state
    numbers and none agree ("Cmd+Shift+4" vs "+5"). (`WRatio` was rejected: for strings of different length it falls
    back to partial_token_set_ratio, which scores any two texts sharing one word at 0.85.)
    Calibration (tests/test_understand.py, 11 real rewordings vs 17 different points of one item): at 0.60 all 11
    rewordings match and 6/17 different points score above; matching is greedy one-to-one, best pair first, so a
    different point only inherits a card when the original point was dropped. At 0.65, 2 rewordings would lose their
    review history. The old SequenceMatcher+Jaccard at 0.55 matched 7/12."""
    from rapidfuzz import fuzz

    sa, sb = _stems(a), _stems(b)
    if not sa or not sb:
        return 0.0
    score = fuzz.token_set_ratio(sa, sb) / 100
    na, nb = set(_NUM.findall(a)), set(_NUM.findall(b))
    return score * 0.75 if na and nb and not (na & nb) else score


def match_insights(old: list[str], new: list[str], threshold: float = CARRY_OVER_SIMILARITY) -> dict[int, int]:
    """Greedy one-to-one pairing of new insights to old ones by text similarity. Returns {new_index: old_index}."""
    pairs = sorted(((carry_similarity(o, n), ni, oi) for oi, o in enumerate(old) for ni, n in enumerate(new)),
                   reverse=True)
    used_new, used_old, out = set(), set(), {}
    for score, ni, oi in pairs:
        if score < threshold:
            break
        if ni in used_new or oi in used_old:
            continue
        out[ni] = oi
        used_new.add(ni); used_old.add(oi)
    return out


CARD_FIELDS = ("user_id", "due_at", "interval_days", "ease", "reps", "lapses", "suspended", "last_reviewed_at",
               "stability", "difficulty", "state", "step")


def _importance(value: str) -> str:
    v = (value or "").strip().lower()
    return v if v in ("core", "supporting", "trivia") else "supporting"
from app.profile import owner_context
from app.storage import Storage
from app.tagging import normalize_entities, normalize_tags, split_names, tag_vocabulary

MAX_TOPICS = 2


class NewTopic(BaseModel):
    name: str
    description: str


class ReelFeatures(BaseModel):
    hook: str
    format: str
    language: str
    has_speech: bool
    call_to_action: str | None


class InsightOut(BaseModel):
    text: str
    importance: str  # core | supporting | trivia
    question: str
    answer: str
    kind: str = "fact"  # fact | principle | tactic
    try_it: str = ""
    at_s: float = -1  # seconds into the video where this is said/shown; -1 if not tied to a moment


class ReelAnalysis(BaseModel):
    title: str
    summary: str
    insights: list[InsightOut]
    topics: list[str]
    new_topics: list[NewTopic]
    tags: list[str]
    entities: list[str]
    collections: list[str] = []
    screen_text: str
    transcript_en: str
    features: ReelFeatures


def _close(schema: dict, defs: dict) -> dict:
    if "$ref" in schema:
        return _close(defs[schema["$ref"].split("/")[-1]], defs)
    out = {k: v for k, v in schema.items() if k not in ("$defs", "title", "default")}
    if out.get("type") == "object" and "properties" in out:
        out["properties"] = {k: _close(v, defs) for k, v in out["properties"].items()}
        out["required"] = list(out["properties"])
        out["additionalProperties"] = False
    if "items" in out:
        out["items"] = _close(out["items"], defs)
    if "anyOf" in out:
        out["anyOf"] = [_close(v, defs) for v in out["anyOf"]]
    return out


def reel_schema() -> dict:
    raw = ReelAnalysis.model_json_schema()
    return _close(raw, raw.get("$defs", {}))


KIND_LABEL = {"instagram": "Instagram reel", "youtube": "YouTube video", "x": "X (Twitter) post",
              "reddit": "Reddit post with top comments", "hn": "Hacker News discussion", "web": "web page / article",
              "image": "screenshot or image", "video": "screen recording of a video",
              "note": "answer the owner saved from asking their own library (a synthesis of earlier saves)"}
VIDEO_KINDS = {"instagram", "youtube"}
LONG_CHARS = 4000
# Self-learning: who the owner is comes from app.profile (learned from behaviour), not a hard-coded persona.
# Prompts: app/prompts/understand*.j2 (overridable with prompts.dir).


def build_prompt(*, frame_names: list[str], transcript: str, transcript_en: str, caption: str | None,
                 note: str | None, screen_text: str, existing_topics: list[dict], kind: str = "instagram",
                 source_title: str | None = None, body_text: str = "", segments: list[dict] | None = None,
                 existing_tags: list[tuple[str, int]] | None = None, craft: str | None = None,
                 collections: list[dict] | None = None, feedback: str | None = None, owner: str | None = None,
                 corrections: list[str] | None = None, options=None, vault_contexts: list[dict] | None = None) -> str:
    """The `understand` prompt (app/prompts/understand.j2). `options` = pipeline.steps.understand (default: config)."""
    from app.prompts import render

    if options is None:
        from app.config import get_settings

        options = get_settings().pipeline.step("understand")
    long = len(body_text or "") + len(transcript or "") > getattr(options, "long_chars", LONG_CHARS)
    max_points = getattr(options, "max_key_points_long", 12) if long else getattr(options, "max_key_points", 8)
    return render("understand", max_key_points=max_points, owner=(owner or "").strip(), kind=kind,
                  kind_label=KIND_LABEL.get(kind, kind), is_video=kind in VIDEO_KINDS, source_title=source_title,
                  existing_topics=existing_topics or [], corrections=corrections or [], collections=collections or [],
                  existing_tags=existing_tags or [], frame_names=frame_names or [], caption=caption,
                  body_text=body_text or "", screen_text=screen_text or "", segments=segments or [],
                  transcript=transcript or "", transcript_en=transcript_en or "", craft=craft, note=note,
                  feedback=feedback, vault_contexts=vault_contexts or [])


class Analyzer(Protocol):
    def analyze(self, *, frames: list[Path], transcript: str, transcript_en: str, caption: str | None,
                note: str | None, screen_text: str, existing_topics: list[dict], kind: str,
                source_title: str | None, body_text: str, segments: list[dict] | None = None,
                existing_tags: list[tuple[str, int]] | None = None, craft: str | None = None,
                collections: list[dict] | None = None, feedback: str | None = None,
                owner: str | None = None, corrections: list[str] | None = None,
                timeout: int | None = None) -> ReelAnalysis: ...
    # Optional: `uses_vaults = True` -> also gets vault_contexts=[{name, context}] (shared vaults holding the save).


class LLMAnalyzer:
    uses_vaults = True

    def __init__(self, model: str | None = None):
        self.model = model  # None = the provider's model for the "pipeline" task

    def analyze(self, *, frames, transcript, transcript_en, caption, note, screen_text, existing_topics,
                kind="instagram", source_title=None, body_text="", segments=None, existing_tags=None, craft=None,
                collections=None, feedback=None, owner=None, corrections=None, timeout=None, vault_contexts=None):
        prompt = build_prompt(frame_names=[f.name for f in frames], transcript=transcript, transcript_en=transcript_en,
                              caption=caption, note=note, screen_text=screen_text, existing_topics=existing_topics,
                              kind=kind, source_title=source_title, body_text=body_text, segments=segments,
                              existing_tags=existing_tags, craft=craft, collections=collections,
                              feedback=feedback, owner=owner, corrections=corrections, vault_contexts=vault_contexts)
        from app.prompts import render

        data = structured(prompt, reel_schema(), task="pipeline", model=self.model, system=render("understand_system"),
                          images=list(frames),
                          timeout=timeout)
        return ReelAnalysis.model_validate(data)


def _collections_for_prompt(session: Session, reel_id: int, user_id: int | None = None) -> list[dict]:
    """The saver's collections (collections are personal), with a few titles already filed in each."""
    out = []
    for c in session.scalars(select(Collection).where(Collection.user_id == user_id)
                             .order_by(Collection.position, Collection.name)):
        titles = session.scalars(select(Reel.title).join(ReelCollection, ReelCollection.reel_id == Reel.id)
                                 .where(ReelCollection.collection_id == c.id, ReelCollection.source.in_(("user", "auto")),
                                        Reel.id != reel_id, Reel.title.is_not(None))
                                 .order_by(ReelCollection.created_at.desc()).limit(4)).all()
        out.append({"name": c.name, "description": c.description, "examples": list(titles)})
    return out


TRUST_MIN_ACCEPTED, TRUST_RATE = 5, 0.8


def collection_trust(session: Session, user_id: int | None = None) -> dict[str, tuple[int, int]]:
    """Per collection of the user: (suggestions they kept, suggestions or auto-filings they removed)."""
    from app.models import Event

    out: dict[str, list[int]] = {}
    q = select(Event.data).where(Event.kind == "collections_set")
    if user_id is not None:
        q = q.where(Event.user_id == user_id)
    for data in session.scalars(q):
        for name in data.get("accepted") or []:
            out.setdefault(name, [0, 0])[0] += 1
        for name in (data.get("dropped") or []) + (data.get("auto_removed") or []):
            out.setdefault(name, [0, 0])[1] += 1
    return {k: (a, d) for k, (a, d) in out.items()}


def trusted(stats: tuple[int, int] | None) -> bool:
    if not stats:
        return False
    a, d = stats
    return a >= TRUST_MIN_ACCEPTED and a / (a + d) >= TRUST_RATE


def topic_corrections(session: Session, limit: int = 6, user_id: int | None = None) -> list[str]:
    """The user's recent topic fixes, as examples for the model to follow."""
    from app.models import Event

    q = select(Event.data, Reel.title).join(Reel, Reel.id == Event.reel_id).where(Event.kind == "topics_changed")
    if user_id is not None:
        q = q.where(Event.user_id == user_id)
    rows = session.execute(q.order_by(Event.created_at.desc()).limit(limit)).all()
    return [f'"{t}": {", ".join(d.get("from") or []) or "(none)"} → {", ".join(d.get("to") or []) or "(none)"}'
            for d, t in rows if t]


def _suggest_collections(session: Session, reel: Reel, names: list[str], user_id: int | None = None) -> None:
    """AI suggestions (source 'ai') in the saver's collections — only while they haven't chosen this item's
    collections themselves. Collections whose suggestions they reliably keep are filed directly (source 'auto', one
    tap undoes it). Other members' collections are never touched."""
    feats = reel.features or {}
    if user_id is None or feats.get("collections_set") or user_id in (feats.get("collections_set_by") or []):
        return
    theirs = select(Collection.id).where(Collection.user_id == user_id)
    by_name = {c.name.lower(): c for c in session.scalars(select(Collection).where(Collection.user_id == user_id))}
    session.execute(delete(ReelCollection).where(ReelCollection.reel_id == reel.id, ReelCollection.source == "ai",
                                                 ReelCollection.collection_id.in_(theirs)))
    mine = set(session.scalars(select(ReelCollection.collection_id).where(ReelCollection.reel_id == reel.id)))
    picked = [by_name[n.strip().lower()] for n in names if n.strip().lower() in by_name][:2]
    session.execute(delete(ReelCollection).where(ReelCollection.reel_id == reel.id, ReelCollection.source == "auto",
                                                 ReelCollection.collection_id.in_(theirs)))
    trust = collection_trust(session, user_id)
    session.add_all(ReelCollection(reel_id=reel.id, collection_id=c.id, source="auto" if trusted(trust.get(c.name)) else "ai")
                    for c in picked if c.id not in mine)
    session.flush()
    session.expire(reel, ["collection_links"])


def understand_step(session: Session, reel: Reel, storage: Storage, analyzer: Analyzer,
                    feedback: str | None = None, timeout: int | None = None, options=None) -> None:
    if options is None:
        from app.config import get_settings

        options = get_settings().pipeline.step("understand")
    max_topics = getattr(options, "max_topics", MAX_TOPICS)
    max_points = max(getattr(options, "max_key_points", 8), getattr(options, "max_key_points_long", 12))
    frames = sorted(storage.absolute(reel.frames_dir).glob("*.jpg")) if reel.frames_dir else []
    counts = dict(session.execute(select(reel_topics.c.topic_id, func.count())
                                  .where(reel_topics.c.reel_id != reel.id).group_by(reel_topics.c.topic_id)).all())
    existing = [{"name": t.name, "description": t.description, "count": counts.get(t.id, 0)}
                for t in session.scalars(select(Topic).order_by(Topic.name))]
    vocabulary = tag_vocabulary(session, exclude_reel_id=reel.id)
    previous = list(reel.topics)
    # One understanding per item, whoever saved it: the first saver's note, profile and collections guide it (as the
    # owner's did before members); shared vaults' contexts are extra background (docs/design/vaults.md).
    from app.vaults import instance_owner_id, savers, shared_contexts

    savers_ = savers(reel)
    primary = savers_[0] if savers_ else instance_owner_id(session)
    contexts = shared_contexts(reel)
    a = analyzer.analyze(
        frames=frames, transcript=reel.transcript_original or "", transcript_en=reel.transcript_en or "",
        caption=reel.caption, note=reel.note_of(primary), screen_text=reel.screen_text or "", existing_topics=existing,
        kind=reel.kind, source_title=reel.source_title, body_text=reel.body_text or "",
        segments=reel.transcript_segments or None, existing_tags=vocabulary,
        craft=((reel.features or {}).get("craft") or {}).get("how_its_made") or None,
        collections=_collections_for_prompt(session, reel.id, primary),
        **({"feedback": feedback} if feedback else {}),
        **({"timeout": timeout} if timeout else {}),
        owner=owner_context(session, primary),
        **({"corrections": fixes} if (fixes := topic_corrections(session, user_id=primary)) else {}),
        **({"vault_contexts": contexts} if contexts and getattr(analyzer, "uses_vaults", False) else {}),
    )
    descriptions = {t.name.strip().lower(): t.description for t in a.new_topics}
    topics: list[Topic] = []
    for name in a.topics:
        name = name.strip()
        if not name or len(topics) >= max_topics:
            continue
        topic = session.scalar(select(Topic).where(func.lower(Topic.name) == name.lower()))
        if topic is None:
            topic = Topic(name=name[:80], description=descriptions.get(name.lower()))
            session.add(topic)
            session.flush()
        if topic not in topics:
            topics.append(topic)
    if not reel.topics_locked:
        reel.topics = topics
    session.flush()
    for old in previous:  # drop topics this change left empty
        if old not in reel.topics and not session.scalar(select(func.count()).select_from(reel_topics)
                                                    .where(reel_topics.c.topic_id == old.id)):
            session.delete(old)
    # Keep review history: carry each old card over to the most similar new insight (wording changes between runs).
    old = [(i.text, [{f: getattr(c, f) for f in CARD_FIELDS} for c in i.cards],
            [(p.week_start, p.status, p.created_at, p.user_id) for p in i.practices], i.feedback) for i in reel.insights]
    reprocessing = bool(reel.insights)
    reel.insights = [Insight(position=n, text=i.text.strip(), importance=_importance(i.importance),
                             question=i.question.strip() or None, answer=i.answer.strip() or None,
                             kind=i.kind if i.kind in ("fact", "principle", "tactic") else "fact",
                             try_it=(i.try_it.strip() or None) if i.kind == "tactic" else None,
                             at_s=i.at_s if i.at_s is not None and i.at_s >= 0 else None)
                     for n, i in enumerate([i for i in a.insights if i.text.strip()][:max_points])]
    matches = match_insights([t for t, *_ in old], [i.text for i in reel.insights])
    for new_idx, old_idx in matches.items():
        _, cards, practices, feedback = old[old_idx]
        reel.insights[new_idx].feedback = feedback  # "not useful" survives rewording
        reel.insights[new_idx].cards = [ReviewCard(**fields) for fields in cards]  # every member's schedule
        reel.insights[new_idx].practices = [Practice(week_start=w, status=st, created_at=c, user_id=u)
                                            for w, st, c, u in practices]
    # Core points go into the Recall of everyone who saved the item (members who only see it in a shared vault star
    # what they want).
    for uid in (savers_ or ([primary] if primary else [])):
        for ins in reel.insights:
            if ins.card_of(uid) is None and auto_recall(ins):
                card = ensure_card(ins, uid)
                if reprocessing:  # don't flood today's recall after a reprocess
                    card.due_at = datetime.now(timezone.utc) + timedelta(days=1)
    reel.title, reel.summary = a.title.strip(), a.summary.strip()
    _suggest_collections(session, reel, a.collections, primary)
    concepts, names = split_names(a.tags)
    reel.tags = normalize_tags(concepts, [t for t, _ in vocabulary])
    reel.screen_text = a.screen_text.strip() or reel.screen_text
    if a.transcript_en.strip() and reel.transcript_original and reel.transcript_lang != "en":
        reel.transcript_en = a.transcript_en.strip()
    reel.features = {**(reel.features or {}), **a.features.model_dump(), "entities": normalize_entities(a.entities + names)}
    session.flush()
