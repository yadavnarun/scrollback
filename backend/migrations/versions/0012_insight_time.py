"""insight timestamp

Revision ID: 0012
"""
from alembic import op

revision = "0012"
down_revision = "0011"


def upgrade() -> None:
    op.execute("ALTER TABLE insights ADD COLUMN IF NOT EXISTS at_s double precision")


def downgrade() -> None:
    op.execute("ALTER TABLE insights DROP COLUMN IF EXISTS at_s")
