"""following creators: polling state and analysis

Revision ID: 0013
"""
from alembic import op

revision = "0013"
down_revision = "0012"

COLS = {"followed_at": "timestamptz", "last_polled_at": "timestamptz", "poll_error": "text", "seen_ids": "jsonb",
        "analysis": "text", "analysis_citations": "jsonb", "analysis_at": "timestamptz"}


def upgrade() -> None:
    for name, typ in COLS.items():
        op.execute(f"ALTER TABLE creators ADD COLUMN IF NOT EXISTS {name} {typ}")


def downgrade() -> None:
    for name in COLS:
        op.execute(f"ALTER TABLE creators DROP COLUMN IF EXISTS {name}")
