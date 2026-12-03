"""topic "What you know" syntheses

Revision ID: 0004
"""
from alembic import op

revision = "0004"
down_revision = "0003"


def upgrade() -> None:
    op.execute("ALTER TABLE topics ADD COLUMN IF NOT EXISTS synthesis text")
    op.execute("ALTER TABLE topics ADD COLUMN IF NOT EXISTS synthesis_citations jsonb")
    op.execute("ALTER TABLE topics ADD COLUMN IF NOT EXISTS synthesis_item_count integer NOT NULL DEFAULT 0")
    op.execute("ALTER TABLE topics ADD COLUMN IF NOT EXISTS synthesis_at timestamptz")


def downgrade() -> None:
    for col in ("synthesis", "synthesis_citations", "synthesis_item_count", "synthesis_at"):
        op.execute(f"ALTER TABLE topics DROP COLUMN IF EXISTS {col}")
