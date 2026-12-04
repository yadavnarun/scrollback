"""Per-topic "What you know": a cited synthesis of everything saved under a topic — one per vault, citing only that
vault's items (`topic_syntheses`). The personal vault's synthesis is what the app showed before vaults existed."""
import logging
from datetime import datetime, timezone
from typing import Protocol

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app import jobs
from app.ask import Source
from app.models import Reel, Topic, TopicSynthesis, VaultItem, reel_topics

log = logging.getLogger("reel.synthesis")
MAX_ITEMS = 30
REFRESH_AFTER_NEW = 3


class Synthesizer(Protocol):
    def synthesize(self, topic: str, sources: list[Source]) -> str: ...


# Prompts: app/prompts/synthesis*.j2 (overridable with prompts.dir).


class LLMSynthesizer:
    SCHEMA = {"type": "object", "additionalProperties": False, "required": ["markdown"],
              "properties": {"markdown": {"type": "string"}}}

    def __init__(self, model: str | None = None):
        self.model = model  # None = the provider's model for the "ask" task

    def synthesize(self, topic: str, sources: list[Source], vault: dict | None = None) -> str:
        from app.ai import structured

        from app.prompts import render

        prompt = render("synthesis", topic=topic, sources=sources)
        system = render("synthesis_system", vault_name=(vault or {}).get("name"), vault_context=(vault or {}).get("context"))
        data = structured(prompt, self.SCHEMA, task="ask", model=self.model, system=system, timeout=240)
        return data["markdown"].strip()


def synthesis_kind(topic_id: int, vault_id: int) -> str:
    return f"synthesize_topic:{topic_id}@{vault_id}"


def _default_vault(session: Session, vault_id: int | None) -> int:
    if vault_id is not None:
        return vault_id
    from app.vaults import instance_owner_id, personal_vault_id

    return personal_vault_id(session, instance_owner_id(session))


def _in_vault(vault_id: int):
    from sqlalchemy import exists

    return exists().where(VaultItem.reel_id == Reel.id, VaultItem.vault_id == vault_id)


def _topic_items(session: Session, topic_id: int, vault_id: int) -> list[Reel]:
    from app.digest import has_substance

    return list(session.scalars(select(Reel).where(Reel.status == "ready", Reel.topics.any(Topic.id == topic_id),
                                                   _in_vault(vault_id), has_substance())
                                .order_by(Reel.created_at.desc(), Reel.id.desc()).limit(MAX_ITEMS)))


def _ready_count(session: Session, topic_id: int, vault_id: int | None = None) -> int:
    vault_id = _default_vault(session, vault_id)
    return session.scalar(select(func.count()).select_from(reel_topics).join(Reel, Reel.id == reel_topics.c.reel_id)
                          .where(reel_topics.c.topic_id == topic_id, Reel.status == "ready", _in_vault(vault_id))) or 0


def _vault_notes(session: Session, vault_id: int, reel_ids: list[int]) -> dict[int, str]:
    """Notes to show the writer: the vault-wide note, and in a personal vault its owner's own note."""
    from app.models import UserNote, Vault

    out = dict(session.execute(select(VaultItem.reel_id, VaultItem.note).where(
        VaultItem.vault_id == vault_id, VaultItem.reel_id.in_(reel_ids), VaultItem.note.is_not(None))).all())
    v = session.get(Vault, vault_id)
    if v is not None and v.kind == "personal" and v.created_by:
        for rid, note in session.execute(select(UserNote.reel_id, UserNote.note).where(
                UserNote.user_id == v.created_by, UserNote.reel_id.in_(reel_ids))).all():
            out[rid] = f"{out[rid]}\n{note}" if out.get(rid) else note
    return out


def synthesize_topic(session: Session, topic_id: int, synthesizer: Synthesizer, vault_id: int | None = None) -> None:
    from app.models import Vault

    vault_id = _default_vault(session, vault_id)
    topic, vault = session.get(Topic, topic_id), session.get(Vault, vault_id)
    if topic is None or vault is None:
        log.warning("topic synthesis %s@%s skipped: no such topic or vault", topic_id, vault_id)
        return
    items = _topic_items(session, topic_id, vault_id)
    if not items:
        log.info("topic synthesis %s@%s skipped: no items with key points", topic_id, vault_id)
        return
    notes = _vault_notes(session, vault_id, [r.id for r in items])
    sources = []
    for n, r in enumerate(items, 1):
        parts = [f"Title: {r.title or r.source_title or ''}", f"Summary: {r.summary or ''}"]
        if r.insights:
            parts.append("Key points:\n" + "\n".join(f"- {i.text}" for i in r.insights if i.importance != "trivia"))
        if notes.get(r.id):
            parts.append(f"Owner's note: {notes[r.id]}")
        sources.append(Source(n=n, reel_id=r.id, title=r.title or r.source_title or "Untitled",
                              creator_handle=r.creator.handle if r.creator else None, text="\n".join(parts)[:2000],
                              thumb_url=f"/media/{r.id}/thumb" if r.thumb_path else None, kind=r.kind))
    extra = {}
    if vault.kind == "shared" and (vault.context or "").strip() and _accepts_vault(synthesizer):
        extra = {"vault": {"name": vault.name, "context": vault.context.strip()}}
    markdown = synthesizer.synthesize(topic.name, sources, **extra)
    ts = session.get(TopicSynthesis, (topic_id, vault_id)) or TopicSynthesis(topic_id=topic_id, vault_id=vault_id)
    ts.markdown = markdown
    ts.citations = [{"n": s.n, "reel_id": s.reel_id, "title": s.title, "creator_handle": s.creator_handle,
                     "thumb_url": s.thumb_url, "kind": s.kind} for s in sources]
    ts.item_count = _ready_count(session, topic_id, vault_id)
    ts.built_at = datetime.now(timezone.utc)
    session.add(ts)
    session.flush()


def _accepts_vault(synthesizer) -> bool:
    import inspect

    try:
        return "vault" in inspect.signature(synthesizer.synthesize).parameters
    except (TypeError, ValueError):
        return False


def maybe_enqueue_synthesis(session: Session, topic: Topic, vault_id: int | None = None) -> bool:
    """Queue a refresh of the topic's synthesis in a vault once it has gained enough new items there."""
    vault_id = _default_vault(session, vault_id)
    count = _ready_count(session, topic.id, vault_id)
    ts = session.get(TopicSynthesis, (topic.id, vault_id))
    if count < REFRESH_AFTER_NEW or count - (ts.item_count if ts else 0) < REFRESH_AFTER_NEW:
        return False
    jobs.enqueue(session, None, kind=synthesis_kind(topic.id, vault_id))
    return True


def after_items_added(session: Session, reel: Reel, vault_ids: list[int]) -> None:
    """A ready item joined these vaults: their topic syntheses may be due a refresh."""
    if reel.status != "ready":
        return  # the pipeline checks when it finishes
    for topic in reel.topics:
        for vid in vault_ids:
            maybe_enqueue_synthesis(session, topic, vid)
