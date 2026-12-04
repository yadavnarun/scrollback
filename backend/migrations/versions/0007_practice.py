"""insight kind/try_it + weekly practice

Revision ID: 0007
"""
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.execute("ALTER TABLE insights ADD COLUMN IF NOT EXISTS kind varchar(20) NOT NULL DEFAULT 'fact'")
    op.execute("ALTER TABLE insights ADD COLUMN IF NOT EXISTS try_it text")
    op.execute("""
        CREATE TABLE IF NOT EXISTS practices (
            id serial PRIMARY KEY,
            insight_id integer NOT NULL REFERENCES insights(id) ON DELETE CASCADE,
            week_start date NOT NULL,
            status varchar(20) NOT NULL DEFAULT 'planned',
            created_at timestamptz NOT NULL DEFAULT now(),
            updated_at timestamptz NOT NULL DEFAULT now(),
            UNIQUE (insight_id, week_start)
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_practices_insight_id ON practices (insight_id)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS practices")
    op.execute("ALTER TABLE insights DROP COLUMN IF EXISTS try_it")
    op.execute("ALTER TABLE insights DROP COLUMN IF EXISTS kind")
