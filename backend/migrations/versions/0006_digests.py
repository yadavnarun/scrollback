"""weekly digests

Revision ID: 0006
"""
from alembic import op

revision = "0006"
down_revision = "0005"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS digests (
            id serial PRIMARY KEY,
            week_start date NOT NULL UNIQUE,
            markdown text NOT NULL,
            citations jsonb,
            item_count integer NOT NULL DEFAULT 0,
            created_at timestamptz NOT NULL DEFAULT now()
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS digests")
