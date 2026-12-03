"""topic merge suggestions

Revision ID: 0005
"""
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.execute("""
        CREATE TABLE IF NOT EXISTS topic_suggestions (
            id serial PRIMARY KEY,
            from_id integer REFERENCES topics(id) ON DELETE CASCADE,
            into_id integer REFERENCES topics(id) ON DELETE CASCADE,
            reason text,
            status varchar(20) NOT NULL DEFAULT 'pending',
            created_at timestamptz NOT NULL DEFAULT now()
        )""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS topic_suggestions")
