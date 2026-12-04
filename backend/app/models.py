from datetime import date, datetime

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger, CheckConstraint, Column, Computed, Date, DateTime, Float, ForeignKey, Index, Integer, SmallInteger,
    String, Table, Text, UniqueConstraint, func,
)
from sqlalchemy import text as sql_text
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, TSVECTOR
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship

EMBED_DIM = 1024  # intfloat/multilingual-e5-large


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
    created_at: Mapped[datetime] = _now()


class Collection(Base):
    """The owner's own buckets (DIY, Projects, Content ideas…) — purpose, not subject; topics are the AI's shelves."""
    __tablename__ = "collections"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(60), unique=True)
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
    synthesis: Mapped[str | None] = mapped_column(Text)
    synthesis_citations: Mapped[list | None] = mapped_column(JSONB)
    synthesis_item_count: Mapped[int] = mapped_column(default=0, server_default="0")
    synthesis_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    reels: Mapped[list["Reel"]] = relationship(secondary=reel_topics, back_populates="topics")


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
    note: Mapped[str | None] = mapped_column(Text)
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

    creator: Mapped[Creator | None] = relationship()
    topics: Mapped[list[Topic]] = relationship(secondary=reel_topics, back_populates="reels")
    collection_links: Mapped[list[ReelCollection]] = relationship(cascade="all, delete-orphan", passive_deletes=True)
    insights: Mapped[list["Insight"]] = relationship(
        order_by="Insight.position", cascade="all, delete-orphan", back_populates="reel"
    )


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
    card: Mapped["ReviewCard | None"] = relationship(back_populates="insight", cascade="all, delete-orphan",
                                                     uselist=False)


class ReviewCard(Base):
    """Spaced-retrieval schedule for one insight (FSRS; see app/review.py)."""
    __tablename__ = "review_cards"
    __table_args__ = (Index("ix_review_cards_due", "due_at", postgresql_where=sql_text("NOT suspended")),)
    id: Mapped[int] = mapped_column(primary_key=True)
    insight_id: Mapped[int] = mapped_column(ForeignKey("insights.id", ondelete="CASCADE"), unique=True)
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
    insight: Mapped[Insight] = relationship(back_populates="card")


class Chunk(Base):
    __tablename__ = "chunks"
    id: Mapped[int] = mapped_column(primary_key=True)
    reel_id: Mapped[int] = mapped_column(ForeignKey("reels.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(20))
    text: Mapped[str] = mapped_column(Text)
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
    """Weekly write-up of what was saved (week starts Monday, local time)."""
    __tablename__ = "digests"
    id: Mapped[int] = mapped_column(primary_key=True)
    week_start: Mapped[date] = mapped_column(Date, unique=True)
    markdown: Mapped[str] = mapped_column(Text)
    citations: Mapped[list | None] = mapped_column(JSONB)
    item_count: Mapped[int] = mapped_column(default=0, server_default="0")
    created_at: Mapped[datetime] = _now()


class Practice(Base):
    """A tactic the owner plans to try in a given week (status planned/done/dropped)."""
    __tablename__ = "practices"
    __table_args__ = (UniqueConstraint("insight_id", "week_start"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    insight_id: Mapped[int] = mapped_column(ForeignKey("insights.id", ondelete="CASCADE"), index=True)
    week_start: Mapped[date] = mapped_column(Date)
    status: Mapped[str] = mapped_column(String(20), default="planned", server_default="planned")
    created_at: Mapped[datetime] = _now()
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(),
                                                 nullable=False)
    insight: Mapped[Insight] = relationship(back_populates="practices")


class PushSubscription(Base):
    __tablename__ = "push_subscriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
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
    created_at: Mapped[datetime] = _now()


class Event(Base):
    """A behaviour signal (star, recall grade, dwell, search click…) the app learns the owner from."""
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)
    kind: Mapped[str] = mapped_column(String(40), index=True)
    reel_id: Mapped[int | None] = mapped_column(ForeignKey("reels.id", ondelete="SET NULL"), index=True)
    insight_id: Mapped[int | None] = mapped_column(ForeignKey("insights.id", ondelete="SET NULL"))
    data: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False,
                                                 index=True)


class Profile(Base):
    """Single row (id=1): what the app has learned about the owner. Owner edits win over the learned text."""
    __tablename__ = "profile"
    __table_args__ = (CheckConstraint("id = 1", name="profile_id_check"),)
    id: Mapped[int] = mapped_column(primary_key=True, default=1, server_default="1", autoincrement=False)
    markdown: Mapped[str] = mapped_column(Text, default="", server_default="")
    learned_context: Mapped[str] = mapped_column(Text, default="", server_default="")
    prompt_context: Mapped[str] = mapped_column(Text, default="", server_default="")
    owner_edited_markdown: Mapped[str | None] = mapped_column(Text)
    built_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signals_count: Mapped[int] = mapped_column(default=0, server_default="0")
    items_count: Mapped[int] = mapped_column(default=0, server_default="0")
    edited_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
