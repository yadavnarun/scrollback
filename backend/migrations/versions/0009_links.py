"""AI-explained links between items

Revision ID: 0009
"""
from alembic import op

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS reel_links (
            id serial PRIMARY KEY,
            reel_id integer NOT NULL REFERENCES reels(id) ON DELETE CASCADE,
            other_id integer NOT NULL REFERENCES reels(id) ON DELETE CASCADE,
            reason text NOT NULL,
            score double precision,
            created_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (reel_id, other_id)
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_reel_links_reel_id ON reel_links (reel_id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_reel_links_other_id ON reel_links (other_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS reel_links")
