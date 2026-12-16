"""The sample library: the fictional demo content (app.sample_content), in two ways.

- `seed_demo_database`: fill an EMPTY database for screenshots and trying the UI (scripts/seed_demo.py, the Docker
  image's `seed-demo` command). Everything belongs to the instance owner; refuses a database that has items.
- `add_sample_library` / `remove_sample_library`: onboarding's "Explore with a sample library", into one user's
  personal vault next to whatever is already there. Every item is marked (`source_key` "sample:<vault>:<n>",
  `features.sample`), and so is everything written around them (citations carry `"sample": true`, collections a
  marker description), so removing it takes away exactly what was added and never a real item. Pieces the user already
  has (this week's digest, a topic's summary, a collection of the same name) are left alone and not duplicated.

Search works for real: chunks are embedded with the configured local model. When that model isn't loaded yet (still
downloading on a fresh install) the chunks are stored without vectors and embedded later (`embed_pending`; the worker's
hourly re-index catches anything left).
"""
import hashlib
import random
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.models import (Chunk, Collection, Conversation, Creator, Digest, Insight, Message, MetricsSnapshot, Profile, Reel,
                        Event, ReelCollection, ReelLink, ReviewCard, Topic, TopicSynthesis, VaultItem)
from app.pipeline.index import index_step
from app.sample_content import COLLECTED, CONVERSATIONS, DIGEST, ITEMS, LINKS, PHOTOS, PROFILE, SYNTHESES, TOPICS

SAMPLE_PREFIX = "sample:"
SAMPLE_COLLECTION = "Sample collection — removed with the sample library."
ASSETS = Path(__file__).resolve().parent / "sample_assets"  # the stock photos PHOTOS points at (see CREDITS.md there)
JUST_SAVED = 6  # the first ITEMS were saved in the last hours (Today's "just understood"); the rest days to weeks ago

# Brand-compatible demo art (coral, tangerine, marker yellow, lime, mint, teal, rose, warm ink) — no purple→blue.
PALETTES = [("#F7D36B", "#F06A3C"), ("#F4A259", "#E8452C"), ("#A8D672", "#2E9E78"), ("#5FC9B3", "#2F8F9D"),
            ("#F4A259", "#F7D36B"), ("#E8738F", "#F4A259"), ("#C6E07A", "#5FC9B3"), ("#3A3330", "#8A7F78")]


class NotEmpty(Exception):
    pass


class AlreadyAdded(Exception):
    pass


def is_sample(reel: Reel) -> bool:
    return (reel.source_key or "").startswith(SAMPLE_PREFIX)


def _prefix(vault_id: int) -> str:
    return f"{SAMPLE_PREFIX}{vault_id}:"


# ---------------------------------------------------------------------------------------------------- artwork

def screenshot(path: Path, lines: list[str]) -> None:
    """A plain phone-screenshot-style card of text (for the demo 'image' item)."""
    from PIL import Image, ImageDraw, ImageFont

    font_path = next((p for p in ("/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Supplemental/Courier New.ttf",
                                  "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf") if Path(p).exists()), None)
    big = ImageFont.truetype(font_path, 54) if font_path else ImageFont.load_default()
    small = ImageFont.truetype(font_path, 34) if font_path else ImageFont.load_default()
    img = Image.new("RGB", (1080, 1920), "#1E1E24")
    d = ImageDraw.Draw(img)
    d.rounded_rectangle((60, 260, 1020, 1500), radius=36, fill="#2A2A33")
    y = 320
    for i, ln in enumerate(lines):
        d.text((110, y), ln, font=big if i == 0 else small, fill="#F2C94C" if i == 0 else "#E8E8EE")
        y += 90 if i == 0 else 70
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, quality=90)


def photo(src: Path, path: Path, portrait: bool) -> None:
    """A stock photo cover-cropped (centred) to the item's thumbnail size."""
    from PIL import Image, ImageOps

    with Image.open(src) as im:
        img = ImageOps.fit(ImageOps.exif_transpose(im).convert("RGB"), (540, 960) if portrait else (960, 540),
                           Image.Resampling.LANCZOS)
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, quality=90, optimize=True, progressive=True)


def thumb(path: Path, label: str, portrait: bool) -> None:
    """Abstract gradient artwork with a short caption, so the demo shows no real person or brand."""
    from PIL import Image, ImageDraw, ImageFilter

    w, h = (540, 960) if portrait else (960, 540)
    seed = int(hashlib.md5(label.encode()).hexdigest(), 16)
    rnd = random.Random(seed)
    a, b = PALETTES[seed % len(PALETTES)]
    img = Image.new("RGB", (w, h), a)
    grad = Image.linear_gradient("L").resize((w, h)).rotate(rnd.choice([0, 45, 90, 135]), expand=False)
    img = Image.composite(Image.new("RGB", (w, h), b), img, grad)
    d = ImageDraw.Draw(img, "RGBA")
    for _ in range(6):
        r = rnd.randint(60, 260)
        x, y = rnd.randint(-r, w), rnd.randint(-r, h)
        d.ellipse((x, y, x + r, y + r), fill=(255, 255, 255, rnd.randint(25, 70)))
    for _ in range(3):  # a few crisp geometric marks on top of the soft blobs
        x, y, s = rnd.randint(0, w), rnd.randint(0, h), rnd.randint(40, 140)
        shape = rnd.choice(["ring", "bar", "dot"])
        if shape == "ring":
            d.ellipse((x, y, x + s, y + s), outline=(255, 255, 255, 160), width=10)
        elif shape == "bar":
            d.rounded_rectangle((x, y, x + s * 2, y + 24), radius=12, fill=(255, 255, 255, 130))
        else:
            d.ellipse((x, y, x + s // 2, y + s // 2), fill=(0, 0, 0, 60))
    img = img.filter(ImageFilter.GaussianBlur(1.5))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path, quality=88)


def this_week() -> date:
    from app.api.practice import this_week as week  # Monday of this week, local time (as digests are dated)

    return week()


# ---------------------------------------------------------------------------------------------------- filling

class _NoVectors:
    """Stands in for the embedder when it isn't loaded yet: chunks are stored without vectors, embedded later."""

    def embed(self, texts, kind="passage"):
        return [None for _ in texts]


def _fill(s: Session, embedder, data_dir: Path, user_id: int, vault_id: int, *, sample: bool) -> dict[str, Reel]:
    now = datetime.now(timezone.utc)
    flag = {"sample": True} if sample else {}
    topics = {n: s.scalar(select(Topic).where(Topic.name == n)) or Topic(name=n, description=d)
              for n, d in TOPICS.items()}
    s.add_all(topics.values())
    by_title: dict[str, Reel] = {}
    reviewed: list[tuple[ReviewCard, datetime]] = []
    for i, (kind, handle, topic, title, summary, tags, portrait, likes, insights, extra) in enumerate(ITEMS):
        platform = kind if kind in ("instagram", "youtube", "x", "reddit", "hn") else "web"
        creator = None if handle is None else s.scalar(select(Creator).where(
            Creator.platform == platform, Creator.handle == handle)) or Creator(platform=platform, handle=handle)
        hints = {k: extra[k] for k in extra if k.startswith("_")}
        extra = {k: v for k, v in extra.items() if k not in hints}
        age = timedelta(hours=2 + i * 3) if i < JUST_SAVED else timedelta(days=3 + i)
        r = Reel(kind=kind, source_key=f"{_prefix(vault_id)}{i}" if sample else f"demo:{i}",
                 url=None if kind in ("image", "video", "note") else f"https://example.com/demo/{i}", title=title,
                 summary=summary, tags=tags, status="ready", creator=creator, topics=[topics[topic]],
                 created_at=now - age, processed_at=now - age + timedelta(minutes=2),
                 duration_s=hints.get("_duration_s", 45.0 + i * 7) if kind in ("instagram", "youtube") else None,
                 features={"thumb_aspect": "portrait" if portrait else "landscape", **extra, **flag},
                 raw_meta={"width": 1080, "height": 1920} if portrait else {"width": 1920, "height": 1080})
        r.vault_items.append(VaultItem(vault_id=vault_id, added_by=user_id, added_at=now - age))
        s.add(r)
        s.flush()
        shot = hints.get("_screenshot")
        if shot:
            rel = f"reels/{r.id}/image-0.jpg"
            screenshot(data_dir / rel, shot)
            r.thumb_path, r.images, r.screen_text = rel, [rel], "\n".join(shot)
        elif title in PHOTOS:
            rel = f"reels/{r.id}/thumb.jpg"
            photo(ASSETS / PHOTOS[title], data_dir / rel, portrait)
            r.thumb_path = rel
        elif kind not in ("hn", "reddit", "note"):
            rel = f"reels/{r.id}/thumb.jpg"
            thumb(data_dir / rel, title, portrait)
            r.thumb_path = rel
        for pos, (text, imp, ikind, q, a, try_it, at) in enumerate(insights):
            ins = Insight(position=pos, text=text, importance=imp, kind=ikind, question=q, answer=a, try_it=try_it,
                          at_s=(pos * 9.0 if at is None else at) if r.duration_s else None)
            r.insights.append(ins)
            if q:  # the user's Recall card: new, due when it was saved (older ones get a review history below)
                card = ReviewCard(user_id=user_id, due_at=min(now - timedelta(hours=1), r.created_at), state=1, step=0)
                ins.cards.append(card)
                if i >= JUST_SAVED:
                    reviewed.append((card, r.created_at))
        if likes:
            s.add(MetricsSnapshot(reel_id=r.id, likes=likes, views=likes * 23, comments=likes // 40))
        s.flush()
        index_step(s, r, embedder or _NoVectors())
        by_title[title] = r
    _review_history(s, reviewed)
    for a, b, reason in LINKS:
        s.add(ReelLink(reel_id=by_title[a].id, other_id=by_title[b].id, reason=reason, score=0.9, kind="same_idea"))
    cols = {c.name: c for c in s.scalars(select(Collection).where(Collection.user_id == user_id))}
    for pos, (name, items) in enumerate(COLLECTED.items()):
        col = cols.get(name) or Collection(user_id=user_id, name=name, position=pos,
                                           description=SAMPLE_COLLECTION if sample else None)
        for title, source in items:
            s.add(ReelCollection(reel_id=by_title[title].id, collection=col, source=source))

    def cite(n: int, title: str) -> dict:
        r = by_title[title]
        return {"n": n, "kind": r.kind, "title": r.title, "reel_id": r.id,
                "thumb_url": f"/media/{r.id}/thumb" if r.thumb_path else None,
                "creator_handle": r.creator.handle if r.creator else None, **flag}
    for question, cited, answer in CONVERSATIONS:
        conv = Conversation(user_id=user_id, scope="all", title=question)
        conv.messages = [Message(role="user", content=question),
                         Message(role="assistant", content=answer, citations=[cite(n, t) for n, t in enumerate(cited, 1)])]
        s.add(conv)
    cited, markdown = DIGEST
    week = this_week()
    if not s.scalar(select(Digest.id).where(Digest.vault_id == vault_id, Digest.week_start == week)):
        s.add(Digest(vault_id=vault_id, week_start=week, item_count=len(ITEMS),
                     citations=[cite(n, t) for n, t in enumerate(cited, 1)], markdown=markdown))
    s.flush()
    for name, (cited, markdown) in SYNTHESES.items():
        if s.get(TopicSynthesis, (topics[name].id, vault_id)) is None:
            s.add(TopicSynthesis(topic_id=topics[name].id, vault_id=vault_id, markdown=markdown,
                                 citations=[cite(n, x) for n, x in enumerate(cited, 1)], item_count=len(cited),
                                 built_at=now))
    s.flush()
    return by_title


def _review_history(s: Session, cards: list[tuple[ReviewCard, datetime]]) -> None:
    """Make Recall look lived-in: replay a daily Recall habit over the cards of the older saves, one session each
    morning up to yesterday (never today, so today's limit is untouched), with the real FSRS scheduler and daily limit.
    What's left due is today's batch, with the cards of the items saved in the last hours. Each answer is logged like a
    real one (a recall_grade event, marked sample), so the Recall streak shows; removing the sample removes them."""
    from app.review import _local_midnight, daily_limit, schedule

    if not cards:
        return
    rnd = random.Random(72)  # the same history every time
    limit = daily_limit()
    midnight = _local_midnight()
    first = min(saved for _, saved in cards)
    for back in range((midnight - first).days + 1, 0, -1):
        session = midnight - timedelta(days=back) + timedelta(hours=8, minutes=rnd.randint(0, 50))
        saved_by = sorted((c for c, saved in cards if saved <= session), key=lambda c: c.due_at)
        due = [c for c in saved_by if c.due_at <= session]
        # A morning with nothing due is a "Practise" morning: one card early, like the button on Today does.
        for card in (due[:limit] or saved_by[:1]):
            grade = rnd.choices(("good", "fuzzy", "forgot"), weights=(78, 15, 7))[0]
            at = session + timedelta(seconds=rnd.randint(10, 300))
            schedule(card, grade, now=at, fuzz=False)
            s.add(Event(user_id=card.user_id, kind="recall_grade", reel_id=card.insight.reel_id,
                        insight_id=card.insight.id, data={"grade": grade, "sample": True}, created_at=at))


def seed_demo_database(s: Session, embedder, data_dir: Path) -> int:
    """The demo library for the instance owner, into an EMPTY database (flushes, doesn't commit). Returns the owner's
    user id."""
    from app.vaults import create_user, instance_owner_id, personal_vault_id

    if s.scalar(select(func.count()).select_from(Reel)):
        raise NotEmpty("This database already has items. Point DATABASE_URL at an empty demo database.")
    owner = instance_owner_id(s) or create_user(s, "Owner", role="owner").id  # the migrations normally make it
    _fill(s, embedder, data_dir, owner, personal_vault_id(s, owner), sample=False)
    profile = s.get(Profile, owner) or Profile(user_id=owner)
    profile.markdown, profile.built_at, profile.signals_count, profile.items_count = (
        PROFILE, datetime.now(timezone.utc), 46, len(ITEMS))
    s.add(profile)
    s.flush()
    return owner


# ---------------------------------------------------------------------------------------------------- one user's

def sample_reels(s: Session, vault_id: int) -> list[Reel]:
    return list(s.scalars(select(Reel).where(Reel.source_key.startswith(_prefix(vault_id), autoescape=True))))


def sample_count(s: Session, user_id: int) -> int:
    from app.vaults import personal_vault_id

    vid = personal_vault_id(s, user_id)
    return s.scalar(select(func.count()).select_from(Reel).where(
        Reel.source_key.startswith(_prefix(vid), autoescape=True))) or 0


def add_sample_library(s: Session, user_id: int, data_dir: Path, embedder=None) -> list[int]:
    """Add the sample library to the user's personal vault (flushes, doesn't commit). `embedder` None = store the
    chunks without vectors (see `embed_pending`). Returns the new item ids."""
    from app.vaults import personal_vault_id

    vid = personal_vault_id(s, user_id)
    if sample_reels(s, vid):
        raise AlreadyAdded("The sample library is already in your library.")
    return [r.id for r in _fill(s, embedder, data_dir, user_id, vid, sample=True).values()]


def embed_pending(s: Session, embedder) -> int:
    """Embed sample chunks stored without vectors. Returns how many items were embedded."""
    ids = list(s.scalars(select(Chunk.reel_id).join(Reel, Reel.id == Chunk.reel_id).where(
        Chunk.embedding.is_(None), Reel.source_key.startswith(SAMPLE_PREFIX, autoescape=True)).distinct()))
    for rid in ids:
        index_step(s, s.get(Reel, rid), embedder)
    s.flush()
    return len(ids)


def remove_sample_library(s: Session, user_id: int) -> list[int]:
    """Take the user's sample library away again: its items and everything that was made for them (flushes, doesn't
    commit). Real items are never touched; a digest or topic summary that also cites real items is rewritten by the
    usual job. Returns the removed item ids (call app.vaults.discard_files for each after committing)."""
    from app.vaults import delete_reel, personal_vault_id

    reels = sample_reels(s, personal_vault_id(s, user_id))
    ids = [r.id for r in reels]
    creators = {r.creator_id for r in reels if r.creator_id}
    topics = {t.id for r in reels for t in r.topics}
    for r in reels:
        delete_reel(s, r)
    s.execute(delete(Event).where(Event.user_id == user_id, Event.data.contains({"sample": True})))
    probe = [{"sample": True}]
    for conv in s.scalars(select(Conversation).where(Conversation.user_id == user_id, Conversation.id.in_(
            select(Message.conversation_id).where(Message.citations.contains(probe))))):
        s.delete(conv)
    for model in (Digest, TopicSynthesis):  # what's left of ours cites nothing but samples (they're gone)
        for row in s.scalars(select(model).where(model.citations.contains(probe))):
            from app.citations import live_citations

            if not live_citations(s, row.citations):
                s.delete(row)
    s.flush()
    for col in s.scalars(select(Collection).where(Collection.user_id == user_id,
                                                  Collection.description == SAMPLE_COLLECTION)):
        if not s.scalar(select(func.count()).select_from(ReelCollection).where(ReelCollection.collection_id == col.id)):
            s.delete(col)
    for t in s.scalars(select(Topic).where(Topic.id.in_(topics or {-1}), Topic.name.in_(list(TOPICS)))):
        if not t.reels:
            s.delete(t)
    for c in s.scalars(select(Creator).where(Creator.id.in_(creators or {-1}))):
        if c.followed_by_id is None and not s.scalar(select(func.count()).select_from(Reel).where(Reel.creator_id == c.id)):
            s.delete(c)
    s.flush()
    return ids
