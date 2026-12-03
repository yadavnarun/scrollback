"""reels.topics_locked — owner-chosen topics survive reprocessing

Revision ID: 0002
"""
from alembic import op

revision = "0002"
down_revision = "0001"


def upgrade() -> None:
    op.execute("ALTER TABLE reels ADD COLUMN IF NOT EXISTS topics_locked boolean NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("ALTER TABLE reels DROP COLUMN IF EXISTS topics_locked")
