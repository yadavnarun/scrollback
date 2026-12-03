"""reels.error_detail: the technical side of a failure (exception text, HTTP status, OS error), kept out of
reels.error, which is now always plain words for the owner

Revision ID: 0019
"""
from alembic import op

revision = "0019"
down_revision = "0018"


def upgrade() -> None:
    op.execute("ALTER TABLE reels ADD COLUMN IF NOT EXISTS error_detail TEXT")


def downgrade() -> None:
    op.execute("ALTER TABLE reels DROP COLUMN IF EXISTS error_detail")
