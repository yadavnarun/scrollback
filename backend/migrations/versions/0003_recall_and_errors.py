"""recall cards, insight importance/question/answer, reel error codes

Revision ID: 0003
"""
from alembic import op

revision = "0003"
down_revision = "0002"


def upgrade() -> None:
    op.execute("ALTER TABLE insights ADD COLUMN IF NOT EXISTS importance varchar(20) NOT NULL DEFAULT 'supporting'")
    op.execute("ALTER TABLE insights ADD COLUMN IF NOT EXISTS question text")
    op.execute("ALTER TABLE insights ADD COLUMN IF NOT EXISTS answer text")
    op.execute("ALTER TABLE reels ADD COLUMN IF NOT EXISTS error_code varchar(30)")
    op.execute("""
        CREATE TABLE IF NOT EXISTS review_cards (
            id serial PRIMARY KEY,
            insight_id integer NOT NULL UNIQUE REFERENCES insights(id) ON DELETE CASCADE,
            due_at timestamptz NOT NULL DEFAULT now(),
            interval_days double precision NOT NULL DEFAULT 0,
            ease double precision NOT NULL DEFAULT 2.5,
            reps integer NOT NULL DEFAULT 0,
            lapses integer NOT NULL DEFAULT 0,
            suspended boolean NOT NULL DEFAULT false,
            last_reviewed_at timestamptz,
            created_at timestamptz NOT NULL DEFAULT now()
        )""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_review_cards_due ON review_cards (due_at) WHERE NOT suspended")
    op.execute("CREATE INDEX IF NOT EXISTS ix_reels_created ON reels (created_at, id)")
    op.execute("CREATE INDEX IF NOT EXISTS ix_reels_tags ON reels USING gin (tags)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS review_cards")
    op.execute("DROP INDEX IF EXISTS ix_reels_tags")
    op.execute("DROP INDEX IF EXISTS ix_reels_created")
    op.execute("ALTER TABLE reels DROP COLUMN IF EXISTS error_code")
    for col in ("answer", "question", "importance"):
        op.execute(f"ALTER TABLE insights DROP COLUMN IF EXISTS {col}")
