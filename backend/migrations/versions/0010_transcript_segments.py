"""timestamped transcript segments

Revision ID: 0010
"""
from alembic import op

revision = "0010"
down_revision = "0009"


def upgrade() -> None:
    op.execute("ALTER TABLE reels ADD COLUMN IF NOT EXISTS transcript_segments jsonb")


def downgrade() -> None:
    op.execute("ALTER TABLE reels DROP COLUMN IF EXISTS transcript_segments")
