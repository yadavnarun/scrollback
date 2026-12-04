"""initial schema (v1), frozen

The tables exactly as the first release created them: app.models as of the generic-items change (b7390e6), the
schema migration 0002 was written against. Every later change is its own migration, so this file must never change
again and must never import app.models: a fresh `alembic upgrade head` and an install upgraded step by step have to
end up with the same schema (tests/test_migrations.py checks both, and that the result matches app.models).

Until this was frozen, 0001 ran `Base.metadata.create_all` with whatever the models were at the time. Installs made
that way are already past 0001 and never run it again; 0020 brings any of them to the same schema as a fresh one.

The DDL below is what SQLAlchemy's create_all emitted for those models (so constraint, index and sequence names are
the same as on those installs): unnamed UNIQUE / PRIMARY KEY / FOREIGN KEY constraints get Postgres's default
names, `index=True` columns get ix_<table>_<column>.

Revision ID: 0001
"""
from alembic import op

revision = "0001"
down_revision = None

TABLES = [  # in dependency order
    """CREATE TABLE IF NOT EXISTS conversations (
        id SERIAL NOT NULL,
        title TEXT,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id)
    )""",
    """CREATE TABLE IF NOT EXISTS creators (
        id SERIAL NOT NULL,
        platform VARCHAR(20) DEFAULT 'instagram' NOT NULL,
        handle VARCHAR(100) NOT NULL,
        display_name VARCHAR(300),
        profile_url TEXT,
        followed BOOLEAN DEFAULT 'false' NOT NULL,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (platform, handle)
    )""",
    """CREATE TABLE IF NOT EXISTS topics (
        id SERIAL NOT NULL,
        name VARCHAR(80) NOT NULL,
        description TEXT,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        UNIQUE (name)
    )""",
    """CREATE TABLE IF NOT EXISTS messages (
        id SERIAL NOT NULL,
        conversation_id INTEGER NOT NULL,
        role VARCHAR(20) NOT NULL,
        content TEXT NOT NULL,
        citations JSONB,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY (conversation_id) REFERENCES conversations (id) ON DELETE CASCADE
    )""",
    "CREATE INDEX IF NOT EXISTS ix_messages_conversation_id ON messages (conversation_id)",
    """CREATE TABLE IF NOT EXISTS reels (
        id SERIAL NOT NULL,
        kind VARCHAR(20) DEFAULT 'instagram' NOT NULL,
        source_key VARCHAR(400) NOT NULL,
        url TEXT,
        source_title TEXT,
        body_text TEXT,
        images JSONB DEFAULT '[]' NOT NULL,
        source VARCHAR(20) DEFAULT 'shared' NOT NULL,
        creator_id INTEGER,
        status VARCHAR(20) DEFAULT 'queued' NOT NULL,
        current_step VARCHAR(20),
        error TEXT,
        note TEXT,
        caption TEXT,
        posted_at TIMESTAMP WITH TIME ZONE,
        duration_s FLOAT,
        raw_meta JSONB,
        video_path TEXT,
        thumb_path TEXT,
        frames_dir TEXT,
        transcript_original TEXT,
        transcript_lang VARCHAR(16),
        transcript_en TEXT,
        screen_text TEXT,
        title TEXT,
        summary TEXT,
        tags TEXT[] DEFAULT '{}' NOT NULL,
        features JSONB,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        updated_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        processed_at TIMESTAMP WITH TIME ZONE,
        PRIMARY KEY (id),
        UNIQUE (source_key),
        FOREIGN KEY (creator_id) REFERENCES creators (id)
    )""",
    """CREATE TABLE IF NOT EXISTS chunks (
        id SERIAL NOT NULL,
        reel_id INTEGER NOT NULL,
        kind VARCHAR(20) NOT NULL,
        text TEXT NOT NULL,
        embedding VECTOR(384),
        tsv TSVECTOR GENERATED ALWAYS AS (to_tsvector('simple', text)) STORED,
        PRIMARY KEY (id),
        FOREIGN KEY (reel_id) REFERENCES reels (id) ON DELETE CASCADE
    )""",
    "CREATE INDEX IF NOT EXISTS ix_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops)",
    "CREATE INDEX IF NOT EXISTS ix_chunks_reel_id ON chunks (reel_id)",
    "CREATE INDEX IF NOT EXISTS ix_chunks_tsv ON chunks USING gin (tsv)",
    """CREATE TABLE IF NOT EXISTS insights (
        id SERIAL NOT NULL,
        reel_id INTEGER NOT NULL,
        position INTEGER NOT NULL,
        text TEXT NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY (reel_id) REFERENCES reels (id) ON DELETE CASCADE
    )""",
    "CREATE INDEX IF NOT EXISTS ix_insights_reel_id ON insights (reel_id)",
    """CREATE TABLE IF NOT EXISTS jobs (
        id SERIAL NOT NULL,
        kind VARCHAR(40) NOT NULL,
        reel_id INTEGER,
        status VARCHAR(20) DEFAULT 'pending' NOT NULL,
        attempts INTEGER DEFAULT '0' NOT NULL,
        run_after TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        locked_at TIMESTAMP WITH TIME ZONE,
        last_error TEXT,
        created_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        PRIMARY KEY (id),
        FOREIGN KEY (reel_id) REFERENCES reels (id) ON DELETE CASCADE
    )""",
    "CREATE INDEX IF NOT EXISTS ix_jobs_reel_id ON jobs (reel_id)",
    """CREATE TABLE IF NOT EXISTS metrics_snapshots (
        id SERIAL NOT NULL,
        reel_id INTEGER NOT NULL,
        captured_at TIMESTAMP WITH TIME ZONE DEFAULT now() NOT NULL,
        views BIGINT,
        likes BIGINT,
        comments BIGINT,
        raw JSONB,
        PRIMARY KEY (id),
        FOREIGN KEY (reel_id) REFERENCES reels (id) ON DELETE CASCADE
    )""",
    "CREATE INDEX IF NOT EXISTS ix_metrics_snapshots_reel_id ON metrics_snapshots (reel_id)",
    """CREATE TABLE IF NOT EXISTS reel_topics (
        reel_id INTEGER NOT NULL,
        topic_id INTEGER NOT NULL,
        PRIMARY KEY (reel_id, topic_id),
        FOREIGN KEY (reel_id) REFERENCES reels (id) ON DELETE CASCADE,
        FOREIGN KEY (topic_id) REFERENCES topics (id) ON DELETE CASCADE
    )""",
]

DROP_ORDER = ["reel_topics", "metrics_snapshots", "jobs", "insights", "chunks", "reels", "messages", "topics",
              "creators", "conversations"]


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    for statement in TABLES:
        op.execute(statement)


def downgrade() -> None:
    # Back to an empty database (the `vector` extension stays: other databases' objects may use it).
    for table in DROP_ORDER:
        op.execute(f"DROP TABLE IF EXISTS {table}")
