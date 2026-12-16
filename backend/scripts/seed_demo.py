"""Fill an EMPTY database with a small, made-up demo library (for screenshots and trying the UI).

Every creator, handle and item here is fictional sample content; thumbnails are generated
abstract artwork. Search works for real: chunks are embedded with the configured local model
(no AI provider is called). Everything belongs to the instance owner (made by the migrations;
sign in with APP_TOKEN) and is filed in their personal vault.

From backend/, with a throwaway database:
    docker compose -f ../docker-compose.dev.yml exec db createdb -U reel reel_demo
    export DATABASE_URL=postgresql+psycopg://reel:reel@localhost:5433/reel_demo DATA_DIR=../data-demo
    uv run alembic upgrade head && uv run python scripts/seed_demo.py

Refuses to run on a database that already has items, so it can't mix into a real library.
"""
import hashlib
import random
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # backend/, for `app` (run as scripts/seed_demo.py)
sys.path.insert(0, str(Path(__file__).resolve().parent))      # scripts/, for demo_content

from PIL import Image, ImageDraw, ImageFilter  # noqa: E402
from sqlalchemy import func, select  # noqa: E402
from sqlalchemy.orm import Session  # noqa: E402

from app.models import (Collection, Conversation, Creator, Digest, Insight, Message, MetricsSnapshot,  # noqa: E402
                        Profile, Reel, ReelCollection, ReelLink, ReviewCard, Topic, TopicSynthesis, VaultItem)
from app.pipeline.index import index_step  # noqa: E402
from app.vaults import create_user, instance_owner_id, personal_vault_id  # noqa: E402
from demo_content import COLLECTED, CONVERSATIONS, DIGEST, ITEMS, LINKS, PROFILE, SYNTHESES, TOPICS  # noqa: E402

# Brand-compatible demo art (coral, tangerine, marker yellow, lime, mint, teal, rose, warm ink) — no purple→blue.
PALETTES = [("#F7D36B", "#F06A3C"), ("#F4A259", "#E8452C"), ("#A8D672", "#2E9E78"), ("#5FC9B3", "#2F8F9D"),
            ("#F4A259", "#F7D36B"), ("#E8738F", "#F4A259"), ("#C6E07A", "#5FC9B3"), ("#3A3330", "#8A7F78")]


def screenshot(path: Path, lines: list[str]) -> None:
    """A plain phone-screenshot-style card of text (for the demo 'image' item)."""
    from PIL import ImageFont
    font_path = next((p for p in ("/System/Library/Fonts/Menlo.ttc", "/System/Library/Fonts/Supplemental/Courier New.ttf")
                      if Path(p).exists()), None)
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


def thumb(path: Path, label: str, portrait: bool) -> None:
    """Abstract gradient artwork with a short caption, so the demo shows no real person or brand."""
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


class NotEmpty(Exception):
    pass


def seed(s: Session, embedder, data_dir: Path) -> int:
    """Add the demo library for the instance owner (flushes, doesn't commit). Returns the owner's user id."""
    if s.scalar(select(func.count()).select_from(Reel)):
        raise NotEmpty("This database already has items. Point DATABASE_URL at an empty demo database.")
    now = datetime.now(timezone.utc)
    owner = instance_owner_id(s) or create_user(s, "Owner", role="owner").id  # the migrations normally make it
    vault = personal_vault_id(s, owner)
    topics = {n: s.scalar(select(Topic).where(Topic.name == n)) or Topic(name=n, description=d)
              for n, d in TOPICS.items()}
    s.add_all(topics.values())
    by_title: dict[str, Reel] = {}
    for i, (kind, handle, topic, title, summary, tags, portrait, likes, insights, extra) in enumerate(ITEMS):
        platform = kind if kind in ("instagram", "youtube", "x", "reddit", "hn") else "web"
        creator = None if handle is None else s.scalar(select(Creator).where(
            Creator.platform == platform, Creator.handle == handle)) or Creator(platform=platform, handle=handle)
        age = timedelta(hours=2 + i * 3) if i < 6 else timedelta(days=3 + i)
        r = Reel(kind=kind, source_key=f"demo:{i}", url=None if kind in ("image", "video", "note") else f"https://example.com/demo/{i}", title=title, summary=summary,
                 tags=tags, status="ready", creator=creator, topics=[topics[topic]],
                 created_at=now - age, processed_at=now - age + timedelta(minutes=2),
                 duration_s=45.0 + i * 7 if kind in ("instagram", "youtube") else None,
                 features={"thumb_aspect": "portrait" if portrait else "landscape", **extra},
                 raw_meta={"width": 1080, "height": 1920} if portrait else {"width": 1920, "height": 1080})
        r.vault_items.append(VaultItem(vault_id=vault, added_by=owner, added_at=now - age))
        s.add(r); s.flush()
        shot = (r.features or {}).pop("_screenshot", None)
        if shot:
            rel = f"reels/{r.id}/image-0.jpg"
            screenshot(data_dir / rel, shot)
            r.thumb_path, r.images, r.screen_text = rel, [rel], "\n".join(shot)
        elif kind not in ("hn", "reddit", "note"):
            rel = f"reels/{r.id}/thumb.jpg"
            thumb(data_dir / rel, title, portrait)
            r.thumb_path = rel
        for pos, (text, imp, ikind, q, a, try_it) in enumerate(insights):
            ins = Insight(position=pos, text=text, importance=imp, kind=ikind, question=q, answer=a, try_it=try_it,
                          at_s=pos * 9.0 if r.duration_s else None)
            r.insights.append(ins)
            if q:  # the owner's Recall card, due now
                ins.cards.append(ReviewCard(user_id=owner, due_at=now - timedelta(hours=1), state=1, step=0))
        if likes:
            s.add(MetricsSnapshot(reel_id=r.id, likes=likes, views=likes * 23, comments=likes // 40))
        s.flush()
        index_step(s, r, embedder)
        by_title[title] = r
    for a, b, reason in LINKS:
        s.add(ReelLink(reel_id=by_title[a].id, other_id=by_title[b].id, reason=reason, score=0.9, kind="same_idea"))
    cols = {c.name: c for c in s.scalars(select(Collection).where(Collection.user_id == owner))}
    for pos, (name, items) in enumerate(COLLECTED.items()):
        col = cols.get(name) or Collection(user_id=owner, name=name, position=pos)
        for title, source in items:
            s.add(ReelCollection(reel_id=by_title[title].id, collection=col, source=source))

    def cite(n: int, title: str) -> dict:
        r = by_title[title]
        return {"n": n, "kind": r.kind, "title": r.title, "reel_id": r.id,
                "thumb_url": f"/media/{r.id}/thumb" if r.thumb_path else None,
                "creator_handle": r.creator.handle if r.creator else None}
    for question, cited, answer in CONVERSATIONS:
        conv = Conversation(user_id=owner, scope="all", title=question)
        conv.messages = [Message(role="user", content=question),
                         Message(role="assistant", content=answer,
                                 citations=[cite(n, t) for n, t in enumerate(cited, 1)])]
        s.add(conv)
    cited, markdown = DIGEST
    s.add(Digest(vault_id=vault, week_start=this_week(), item_count=len(ITEMS),
                 citations=[cite(n, t) for n, t in enumerate(cited, 1)], markdown=markdown))
    for name, (cited, markdown) in SYNTHESES.items():
        s.add(TopicSynthesis(topic_id=topics[name].id, vault_id=vault, markdown=markdown,
                             citations=[cite(n, x) for n, x in enumerate(cited, 1)], item_count=len(cited),
                             built_at=now))
    profile = s.get(Profile, owner) or Profile(user_id=owner)
    profile.markdown, profile.built_at, profile.signals_count, profile.items_count = PROFILE, now, 46, len(ITEMS)
    s.add(profile)
    s.flush()
    return owner


def this_week() -> date:
    from app.api.practice import this_week as week  # Monday of this week, local time (as digests are dated)

    return week()


def main() -> None:
    from app.config import get_settings
    from app.db import session_factory
    from app.deps import get_embedder

    settings = get_settings()
    with session_factory()() as s:
        try:
            seed(s, get_embedder(), settings.data_dir)
        except NotEmpty as e:
            sys.exit(str(e))
        s.commit()
    print(f"Seeded {len(ITEMS)} demo items into {settings.database_url.rsplit('@', 1)[-1]}")


if __name__ == "__main__":
    main()
