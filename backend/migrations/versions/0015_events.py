"""self-learning: behaviour signals (events), key-point feedback, and the learned owner profile

Revision ID: 0015
"""
from alembic import op

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    op.execute("""CREATE TABLE IF NOT EXISTS events (
        id BIGSERIAL PRIMARY KEY, kind VARCHAR(40) NOT NULL,
        reel_id INTEGER REFERENCES reels(id) ON DELETE SET NULL,
        insight_id INTEGER REFERENCES insights(id) ON DELETE SET NULL,
        data JSONB NOT NULL DEFAULT '{}'::jsonb, created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_events_created_at ON events (created_at)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_events_kind ON events (kind)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_events_reel_id ON events (reel_id)")
    op.execute("ALTER TABLE insights ADD COLUMN IF NOT EXISTS feedback VARCHAR(20)")
    op.execute("""CREATE TABLE IF NOT EXISTS profile (
        id INTEGER PRIMARY KEY DEFAULT 1 CHECK (id = 1),
        markdown TEXT NOT NULL DEFAULT '', learned_context TEXT NOT NULL DEFAULT '',
        prompt_context TEXT NOT NULL DEFAULT '', owner_edited_markdown TEXT,
        built_at TIMESTAMPTZ, signals_count INTEGER NOT NULL DEFAULT 0, items_count INTEGER NOT NULL DEFAULT 0,
        edited_at TIMESTAMPTZ)""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS profile")
    op.execute("ALTER TABLE insights DROP COLUMN IF EXISTS feedback")
    op.execute("DROP TABLE IF EXISTS events")
