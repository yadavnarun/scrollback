from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger, Column, Computed, Date, DateTime, Float, ForeignKey, Index, Integer, SmallInteger,
    String, Table, Text, UniqueConstraint, func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

EMBED_DIM = 1024  # multilingual-e5-large (and its int8 export); app.search_models resizes it for other models


class Base(DeclarativeBase):
    pass


def _now():
    return mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)


reel_topics = Table(
    "reel_topics",
    Base.metadata,
    Column("reel_id", ForeignKey("reels.id", ondelete="CASCADE"), primary_key=True),
    Column("topic_id", ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True),
)


class Creator(Base):
    __tablename__ = "creators"
    __table_args__ = (UniqueConstraint("platform", "handle"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    platform: Mapped[str] = mapped_column(String(20), default="instagram", server_default="instagram")
    handle: Mapped[str] = mapped_column(String(100))
    display_name: Mapped[str | None] = mapped_column(String(300))
    profile_url: Mapped[str | None] = mapped_column(Text)
    followed: Mapped[bool] = mapped_column(default=False, server_default="false")
    followed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_polled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    poll_error: Mapped[str | None] = mapped_column(Text)
    seen_ids: Mapped[list | None] = mapped_column(JSONB)
    analysis: Mapped[str | None] = mapped_column(Text)
    analysis_citations: Mapped[list | None] = mapped_column(JSONB)
    analysis_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    followed_by_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))  # new posts go to their personal vault
    created_at: Mapped[datetime] = _now()


class User(Base):
    """A person on this server. role 'owner' = the instance owner (the first user; signs in with APP_TOKEN too)."""
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    email: Mapped[str | None] = mapped_column(String(200), unique=True)
    role: Mapped[str] = mapped_column(String(10), default="member", server_default="member")  # owner | member
    created_at: Mapped[datetime] = _now()
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DeviceSession(Base):
    """A signed-in device (browser cookie). Revocable; only the SHA-256 of the token is stored."""
    __tablename__ = "sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    label: Mapped[str | None] = mapped_column(String(200))
    created_at: Mapped[datetime] = _now()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApiToken(Base):
    """A personal access token (browser extension, iOS Shortcut): Bearer auth as its user. Stored hashed."""
    __tablename__ = "api_tokens"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    name: Mapped[str] = mapped_column(String(80))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    prefix: Mapped[str] = mapped_column(String(16))  # the first characters, so the owner can tell tokens apart
    created_at: Mapped[datetime] = _now()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Vault(Base):
    """A library: every user has one 'personal' vault; 'shared' vaults have several members."""
    __tablename__ = "vaults"
    __table_args__ = (Index("ux_vaults_personal", "created_by", unique=True, postgresql_where=sql_text("kind = 'personal'")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80))
    kind: Mapped[str] = mapped_column(String(10), default="shared", server_default="shared")  # personal | shared
    context: Mapped[str | None] = mapped_column(Text)  # steers summaries and answers in this vault
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    members: Mapped[list["VaultMember"]] = relationship(cascade="all, delete-orphan", passive_deletes=True,
                                                        back_populates="vault")


class VaultMember(Base):
    __tablename__ = "vault_members"
    __table_args__ = (Index("ix_vault_members_user", "user_id"),)
    vault_id: Mapped[int] = mapped_column(ForeignKey("vaults.id", ondelete="CASCADE"), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role: Mapped[str] = mapped_column(String(10), default="viewer", server_default="viewer")  # owner | editor | viewer
    created_at: Mapped[datetime] = _now()
    vault: Mapped[Vault] = relationship(back_populates="members")
    user: Mapped[User] = relationship(lazy="joined")


class Invite(Base):
    """A single-use, expiring sign-in link. kind 'member' makes a new user (optionally joining `vault_id` with
    `role`); kind 'device' signs `user_id` in on another device. Only the SHA-256 of the token is stored."""
    __tablename__ = "invites"
    id: Mapped[int] = mapped_column(primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    kind: Mapped[str] = mapped_column(String(10), default="member", server_default="member")  # member | device
    created_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    vault_id: Mapped[int | None] = mapped_column(ForeignKey("vaults.id", ondelete="CASCADE"))
    role: Mapped[str | None] = mapped_column(String(10))
    name: Mapped[str | None] = mapped_column(String(80))
    created_at: Mapped[datetime] = _now()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    used_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Collection(Base):
    """A user's own buckets (DIY, Projects, Content ideas…) — purpose, not subject; topics are the AI's shelves."""
    __tablename__ = "collections"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str | None] = mapped_column(Text)
    position: Mapped[int] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = _now()


class ReelCollection(Base):
    """An item in a collection. source 'user' = the owner put it there; 'ai' = suggested, not yet confirmed."""
    __tablename__ = "reel_collections"
    __table_args__ = (Index("ix_reel_collections_collection", "collection_id"),)
    reel_id: Mapped[int] = mapped_column(ForeignKey("reels.id", ondelete="CASCADE"), primary_key=True)
    collection_id: Mapped[int] = mapped_column(ForeignKey("collections.id", ondelete="CASCADE"), primary_key=True)
    source: Mapped[str] = mapped_column(String(10), default="user", server_default="user")
    created_at: Mapped[datetime] = _now()
    collection: Mapped[Collection] = relationship(lazy="joined")


class Topic(Base):
    __tablename__ = "topics"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(80), unique=True)
    description: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    reels: Mapped[list["Reel"]] = relationship(secondary=reel_topics, back_populates="topics")


class Import(Base):
    """A bulk import (app/importer.py, docs/importing.md): links found in a paste or an export file. A 'draft' holds
    the parsed links (`entries`) until the user chooses what to queue; then it is 'running' (or 'paused' /
    'cancelled') and its items are the reels whose import_id points here."""
    __tablename__ = "imports"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft", server_default="draft")  # draft|running|paused|cancelled
    source: Mapped[str] = mapped_column(String(40), default="text", server_default="text")    # what the input looked like
    filename: Mapped[str | None] = mapped_column(Text)
    mode: Mapped[str] = mapped_column(String(10), default="full", server_default="full")       # full | quick
    vault_ids: Mapped[list] = mapped_column(JSONB, default=list, server_default=sql_text("'[]'::jsonb"))
    entries: Mapped[list] = mapped_column(JSONB, default=list, server_default=sql_text("'[]'::jsonb"))
    stats: Mapped[dict] = mapped_column(JSONB, default=dict, server_default=sql_text("'{}'::jsonb"))
    created_at: Mapped[datetime] = _now()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Reel(Base):
    __tablename__ = "reels"
    __table_args__ = (
        Index("ix_reels_created", "created_at", "id"),
        Index("ix_reels_tags", "tags", postgresql_using="gin"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(20), default="instagram", server_default="instagram")
    source_key: Mapped[str] = mapped_column(String(400), unique=True)
    url: Mapped[str | None] = mapped_column(Text)
    source_title: Mapped[str | None] = mapped_column(Text)
    body_text: Mapped[str | None] = mapped_column(Text)
    images: Mapped[list[str]] = mapped_column(JSONB, default=list, server_default="[]")
    source: Mapped[str] = mapped_column(String(20), default="shared", server_default="shared")
    creator_id: Mapped[int | None] = mapped_column(ForeignKey("creators.id"))
    status: Mapped[str] = mapped_column(String(20), default="queued", server_default="queued")
    current_step: Mapped[str | None] = mapped_column(String(20))
    error: Mapped[str | None] = mapped_column(Text)
    error_code: Mapped[str | None] = mapped_column(String(30))
    error_detail: Mapped[str | None] = mapped_column(Text)  # technical detail of `error` (logs/debugging, not shown)
    caption: Mapped[str | None] = mapped_column(Text)
    posted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration_s: Mapped[float | None] = mapped_column(Float)
    raw_meta: Mapped[dict | None] = mapped_column(JSONB)
    video_path: Mapped[str | None] = mapped_column(Text)
    thumb_path: Mapped[str | None] = mapped_column(Text)
    frames_dir: Mapped[str | None] = mapped_column(Text)
    transcript_original: Mapped[str | None] = mapped_column(Text)
    transcript_lang: Mapped[str | None] = mapped_column(String(16))
    transcript_en: Mapped[str | None] = mapped_column(Text)
    transcript_segments: Mapped[list | None] = mapped_column(JSONB)
    screen_text: Mapped[str | None] = mapped_column(Text)
    title: Mapped[str | None] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    tags: Mapped[list[str]] = mapped_column(ARRAY(Text), default=list, server_default="{}")
    features: Mapped[dict | None] = mapped_column(JSONB)
    topics_locked: Mapped[bool] = mapped_column(default=False, server_default="false")
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )
    processed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # the bulk import that created it (app/importer.py); such items also have source "import"
    import_id: Mapped[int | None] = mapped_column(ForeignKey("imports.id", ondelete="SET NULL"), index=True)

    creator: Mapped[Creator | None] = relationship()
    topics: Mapped[list[Topic]] = relationship(secondary=reel_topics, back_populates="reels")
    collection_links: Mapped[list[ReelCollection]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    insights: Mapped[list["Insight"]] = relationship(
        order_by="Insight.position", cascade="all, delete-orphan", back_populates="reel"
    )
    vault_items: Mapped[list["VaultItem"]] = relationship(cascade="all, delete-orphan", passive_deletes=True,
                                                          back_populates="reel")
    user_notes: Mapped[list["UserNote"]] = relationship(cascade="all, delete-orphan", passive_deletes=True)

    @property
    def thumb_url(self) -> str | None:
        """Where the app gets the thumbnail. The version changes when the item is processed again, so a device can keep
        the picture for good instead of asking again every day (app.api.media)."""
        if not self.thumb_path:
            return None
        return f"/media/{self.id}/thumb" + (f"?v={int(self.processed_at.timestamp())}" if self.processed_at else "")

    def note_of(self, user_id: int | None) -> str | None:
        """This user's own note on the item (notes are private)."""
        return next((n.note for n in self.user_notes if n.user_id == user_id), None) if user_id else None


class VaultItem(Base):
    """A reel in a vault. `note` is the vault-wide "why we saved this"; a reel is processed once, whatever holds it."""
    __tablename__ = "vault_items"
    __table_args__ = (Index("ix_vault_items_reel", "reel_id"), Index("ix_vault_items_added", "vault_id", "added_at"))
    vault_id: Mapped[int] = mapped_column(ForeignKey("vaults.id", ondelete="CASCADE"), primary_key=True)
    reel_id: Mapped[int] = mapped_column(ForeignKey("reels.id", ondelete="CASCADE"), primary_key=True)
    added_by: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="SET NULL"))
    note: Mapped[str | None] = mapped_column(Text)
    added_at: Mapped[datetime] = _now()
    reel: Mapped[Reel] = relationship(back_populates="vault_items")
    vault: Mapped[Vault] = relationship(lazy="joined")


class UserNote(Base):
    """A user's private note on an item."""
    __tablename__ = "user_notes"
    __table_args__ = (Index("ix_user_notes_reel", "reel_id"),)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    reel_id: Mapped[int] = mapped_column(ForeignKey("reels.id", ondelete="CASCADE"), primary_key=True)
    note: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
                                                 nullable=False)


class TopicSynthesis(Base):
    """'What you know' for one topic in one vault (cites only that vault's items)."""
    __tablename__ = "topic_syntheses"
    topic_id: Mapped[int] = mapped_column(ForeignKey("topics.id", ondelete="CASCADE"), primary_key=True)
    vault_id: Mapped[int] = mapped_column(ForeignKey("vaults.id", ondelete="CASCADE"), primary_key=True)
    markdown: Mapped[str] = mapped_column(Text)
    citations: Mapped[list | None] = mapped_column(JSONB)
    item_count: Mapped[int] = mapped_column(default=0, server_default="0")
    built_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Insight(Base):
    __tablename__ = "insights"
    id: Mapped[int] = mapped_column(primary_key=True)
    reel_id: Mapped[int] = mapped_column(ForeignKey("reels.id", ondelete="CASCADE"), index=True)
    position: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(Text)
    importance: Mapped[str] = mapped_column(String(20), default="supporting", server_default="supporting")
    question: Mapped[str | None] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(20), default="fact", server_default="fact")  # fact | principle | tactic
    at_s: Mapped[float | None] = mapped_column(Float)  # where in the video this comes from
    try_it: Mapped[str | None] = mapped_column(Text)
    feedback: Mapped[str | None] = mapped_column(String(20))  # "not_useful" when the owner said so (self-learning)
    reel: Mapped[Reel] = relationship(back_populates="insights")
    practices: Mapped[list["Practice"]] = relationship(back_populates="insight", cascade="all, delete-orphan")
    cards: Mapped[list["ReviewCard"]] = relationship(back_populates="insight", cascade="all, delete-orphan")

    def card_of(self, user_id: int | None) -> "ReviewCard | None":
        """This user's Recall card for the point (Recall is personal)."""
        return next((c for c in self.cards if c.user_id == user_id), None)

    def practices_of(self, user_id: int | None) -> list["Practice"]:
        return [p for p in self.practices if p.user_id == user_id]


class ReviewCard(Base):
    """One user's spaced-retrieval schedule for one insight (FSRS; see app/review.py)."""
    __tablename__ = "review_cards"
    __table_args__ = (Index("ix_review_cards_due", "user_id", "due_at", postgresql_where=sql_text("NOT suspended")),
                      UniqueConstraint("insight_id", "user_id"))
    id: Mapped[int] = mapped_column(primary_key=True)
    insight_id: Mapped[int] = mapped_column(ForeignKey("insights.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    due_at: Mapped[datetime] = _now()
    interval_days: Mapped[float] = mapped_column(Float, default=0, server_default=sql_text("0"))
    ease: Mapped[float] = mapped_column(Float, default=2.5, server_default=sql_text("2.5"))
    reps: Mapped[int] = mapped_column(default=0, server_default="0")
    lapses: Mapped[int] = mapped_column(default=0, server_default="0")
    suspended: Mapped[bool] = mapped_column(default=False, server_default="false")
    last_reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # FSRS memory state (NULL stability = never reviewed under FSRS; state: 1 learning, 2 review, 3 relearning)
    stability: Mapped[float | None] = mapped_column(Float)
    difficulty: Mapped[float | None] = mapped_column(Float)
    state: Mapped[int | None] = mapped_column(SmallInteger)
    step: Mapped[int | None] = mapped_column()
    created_at: Mapped[datetime] = _now()
    insight: Mapped[Insight] = relationship(back_populates="cards")


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    reel_id: Mapped[int] = mapped_column(ForeignKey("reels.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
    # A note chunk is private to its writer (user_id) or to a vault (vault_id, the vault-wide note); NULL = shared.
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    vault_id: Mapped[int | None] = mapped_column(ForeignKey("vaults.id", ondelete="CASCADE"))
    embedding = mapped_column(Vector(EMBED_DIM))
    tsv = mapped_column(TSVECTOR, Computed("to_tsvector('simple', text)", persisted=True))
    __table_args__ = (
        Index("ix_chunks_embedding", "embedding", postgresql_using="hnsw",
              postgresql_ops={"embedding": "vector_cosine_ops"}),
        Index("ix_chunks_tsv", "tsv", postgresql_using="gin"),
    )


class MetricsSnapshot(Base):
    __tablename__ = "metrics_snapshots"
    id: Mapped[int] = mapped_column(primary_key=True)
    reel_id: Mapped[int] = mapped_column(ForeignKey("reels.id", ondelete="CASCADE"), index=True)
    captured_at: Mapped[datetime] = _now()
    views: Mapped[int | None] = mapped_column(BigInteger)
    likes: Mapped[int | None] = mapped_column(BigInteger)
    comments: Mapped[int | None] = mapped_column(BigInteger)
    raw: Mapped[dict | None] = mapped_column(JSONB)


class Job(Base):
    """Read-only view of the Procrastinate queue (`procrastinate_jobs`) in the old `jobs` shape: kind strings,
    reel_id, and statuses pending / running / done / failed (+ cancelled / aborted). Created in migration 0017;
    queue jobs with app.jobs.enqueue, never by inserting here. The old `jobs` table is no longer used."""
    __tablename__ = "job_queue"
    __table_args__ = {"info": {"is_view": True}}
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    task_name: Mapped[str] = mapped_column(String(128))
    kind: Mapped[str] = mapped_column(Text)
    reel_id: Mapped[int | None] = mapped_column()
    status: Mapped[str] = mapped_column(Text)
    attempts: Mapped[int] = mapped_column()
    run_after: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Conversation(Base):
    __tablename__ = "conversations"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scope: Mapped[str] = mapped_column(String(40), default="all", server_default="all")  # all | personal | vault:<id>
    title: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()
    messages: Mapped[list["Message"]] = relationship(
        order_by="Message.id", cascade="all, delete-orphan", back_populates="conversation"
    )


class Message(Base):
    __tablename__ = "messages"
    id: Mapped[int] = mapped_column(primary_key=True)
    conversation_id: Mapped[int] = mapped_column(ForeignKey("conversations.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(20))
    content: Mapped[str] = mapped_column(Text)
    citations: Mapped[list | None] = mapped_column(JSONB)
    created_at: Mapped[datetime] = _now()
    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class TopicSuggestion(Base):
    """A proposed topic merge (status pending/accepted/dismissed), or a 'run' marker for the weekly tidy-up."""
    __tablename__ = "topic_suggestions"
    id: Mapped[int] = mapped_column(primary_key=True)
    from_id: Mapped[int | None] = mapped_column(ForeignKey("topics.id", ondelete="CASCADE"))
    into_id: Mapped[int | None] = mapped_column(ForeignKey("topics.id", ondelete="CASCADE"))
    reason: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), default="pending", server_default="pending")
    created_at: Mapped[datetime] = _now()


class Digest(Base):
    """Weekly write-up of what was saved to one vault (week starts Monday, local time)."""
    __tablename__ = "digests"
    __table_args__ = (UniqueConstraint("vault_id", "week_start"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    vault_id: Mapped[int] = mapped_column(ForeignKey("vaults.id", ondelete="CASCADE"))
    week_start: Mapped[date] = mapped_column(Date)
    markdown: Mapped[str] = mapped_column(Text)
    citations: Mapped[list | None] = mapped_column(JSONB)
    item_count: Mapped[int] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = _now()


class Practice(Base):
    """A tactic a user plans to try in a given week (status planned/done/dropped)."""
    __tablename__ = "practices"
    __table_args__ = (UniqueConstraint("user_id", "insight_id", "week_start"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    insight_id: Mapped[int] = mapped_column(ForeignKey("insights.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    week_start: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="planned", server_default="planned")
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
                                                 nullable=False)
    insight: Mapped[Insight] = relationship(back_populates="practices")


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    endpoint: Mapped[str] = mapped_column(Text, unique=True)
    p256dh: Mapped[str] = mapped_column(Text)
    auth: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = _now()


class ReelLink(Base):
    """An AI-explained connection between two saved items."""
    __tablename__ = "reel_links"
    __table_args__ = (UniqueConstraint("reel_id", "other_id"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    reel_id: Mapped[int] = mapped_column(ForeignKey("reels.id", ondelete="CASCADE"), index=True)
    other_id: Mapped[int] = mapped_column(ForeignKey("reels.id", ondelete="CASCADE"), index=True)
    reason: Mapped[str] = mapped_column(Text)
    score: Mapped[float | None] = mapped_column(Float)
    # same_idea | example_of | builds_on | contradicts | same_subject | related (NULL: made before kinds existed)
    kind: Mapped[str | None] = mapped_column(String(20))
    created_at: Mapped[datetime] = _now()


class Node(Base):
    """One researched thing a save mentions (a paper, book, person, tool, concept, claim…), shared by every save that
    mentions it. `body` is a cited explainer: [n] refers to sources[n-1]. See app/research.py."""
    __tablename__ = "nodes"
    id: Mapped[int] = mapped_column(primary_key=True)
    key: Mapped[str] = mapped_column(String(300), unique=True)
    kind: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(Text)
    summary: Mapped[str | None] = mapped_column(Text)
    body: Mapped[str | None] = mapped_column(Text)
    facts: Mapped[list] = mapped_column(JSONB, server_default=sql_text("'[]'::jsonb"), default=list)
    sources: Mapped[list] = mapped_column(JSONB, server_default=sql_text("'[]'::jsonb"), default=list)
    leads: Mapped[list] = mapped_column(JSONB, server_default=sql_text("'[]'::jsonb"), default=list)
    meta: Mapped[dict] = mapped_column(JSONB, server_default=sql_text("'{}'::jsonb"), default=dict)
    status: Mapped[str] = mapped_column(String(20), server_default="pending", default="pending")
    error: Mapped[str | None] = mapped_column(Text)
    researched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)
    mentions: Mapped[list["ReelNode"]] = relationship(back_populates="node", cascade="all, delete-orphan",
                                                      foreign_keys="ReelNode.node_id")


class ReelNode(Base):
    """A node hanging off a save: what the save says about it, and how the sources compare (`check`)."""
    __tablename__ = "reel_nodes"
    reel_id: Mapped[int] = mapped_column(ForeignKey("reels.id", ondelete="CASCADE"), primary_key=True)
    node_id: Mapped[int] = mapped_column(ForeignKey("nodes.id", ondelete="CASCADE"), primary_key=True, index=True)
    position: Mapped[int] = mapped_column(server_default="0", default=0)
    mention: Mapped[str | None] = mapped_column(Text)
    check: Mapped[dict | None] = mapped_column(JSONB)
    via_node_id: Mapped[int | None] = mapped_column(ForeignKey("nodes.id", ondelete="SET NULL"))
    created_at: Mapped[datetime] = _now()
    node: Mapped[Node] = relationship(back_populates="mentions", foreign_keys=[node_id])
    reel: Mapped["Reel"] = relationship()


theme_items = Table(
    "theme_items",
    Base.metadata,
    Column("theme_id", ForeignKey("themes.id", ondelete="CASCADE"), primary_key=True),
    Column("reel_id", ForeignKey("reels.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class Theme(Base):
    """An emergent cluster of a user's saves (app/themes.py). Level 1 = broad; level 2 = a sub-theme (parent_id)."""
    __tablename__ = "themes"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    parent_id: Mapped[int | None] = mapped_column(ForeignKey("themes.id", ondelete="CASCADE"))
    level: Mapped[int] = mapped_column(SmallInteger, server_default=sql_text("1"), default=1)
    name: Mapped[str] = mapped_column(Text)
    description: Mapped[str | None] = mapped_column(Text)
    terms: Mapped[list] = mapped_column(JSONB, server_default=sql_text("'[]'::jsonb"), default=list)
    size: Mapped[int] = mapped_column(server_default="0", default=0)
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(),
                                                 onupdate=func.now(), nullable=False)
    reels: Mapped[list["Reel"]] = relationship(secondary=theme_items)


class TagAlias(Base):
    """A near-duplicate tag and the one spelling it was merged into (app/tag_tidy.py)."""
    __tablename__ = "tag_aliases"
    alias: Mapped[str] = mapped_column(String(100), primary_key=True)
    canonical: Mapped[str] = mapped_column(String(100))
    created_at: Mapped[datetime] = _now()


class Event(Base):
    """A behaviour signal (star, recall grade, dwell, search click…) the app learns a user from."""
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    reel_id: Mapped[int | None] = mapped_column(ForeignKey("reels.id", ondelete="SET NULL"), index=True)
    insight_id: Mapped[int | None] = mapped_column(ForeignKey("insights.id", ondelete="SET NULL"))
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False,
                                                 index=True)


class Profile(Base):
    """One row per user: what the app has learned about them. Their own edits win over the learned text."""
    __tablename__ = "profile"
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True,
                                         autoincrement=False)
    markdown: Mapped[str] = mapped_column(Text, default="", server_default="")
    learned_context: Mapped[str] = mapped_column(Text, default="", server_default="")
    prompt_context: Mapped[str] = mapped_column(Text, default="", server_default="")
    owner_edited_markdown: Mapped[str | None] = mapped_column(Text)
    built_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signals_count: Mapped[int] = mapped_column(default=0, server_default="0")
    items_count: Mapped[int] = mapped_column(default=0, server_default="0")
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AppMeta(Base):
    """Install-wide facts the app records about itself, e.g. which search models it uses (app.search_models)."""
    __tablename__ = "app_meta"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
    updated_at: Mapped[datetime] = _now()
