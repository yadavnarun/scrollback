"""recall cards move from SM-2 to FSRS: store each card's FSRS memory state

Existing cards are converted in place:
- never reviewed (reps = 0): stay new — state 1 (learning), step 0, no stability/difficulty yet;
- reviewed (reps > 0): state 2 (review) with stability = last interval in days (at 90% desired retention the FSRS
  interval is ~= stability, so the next due date stays where SM-2 put it) and difficulty from the SM-2 ease
  (2.5 -> 5, 1.3 -> 9, +0.5 per lapse, clamped to 1..10) — same formula as app.review.seed_difficulty.
due_at, reps, lapses and last_reviewed_at are untouched. `ease` is kept (legacy, read-only from now on).

Revision ID: 0016
"""
from alembic import op

revision = "0016"
down_revision = "0015"


def upgrade() -> None:
    op.execute("ALTER TABLE review_cards ADD COLUMN IF NOT EXISTS stability DOUBLE PRECISION")
    op.execute("ALTER TABLE review_cards ADD COLUMN IF NOT EXISTS difficulty DOUBLE PRECISION")
    op.execute("ALTER TABLE review_cards ADD COLUMN IF NOT EXISTS state SMALLINT")
    op.execute("ALTER TABLE review_cards ADD COLUMN IF NOT EXISTS step INTEGER")
    op.execute("""UPDATE review_cards SET state = 1, step = 0
                  WHERE state IS NULL AND COALESCE(reps, 0) = 0""")
    op.execute("""UPDATE review_cards SET state = 2, step = NULL,
                    stability = GREATEST(COALESCE(interval_days, 1), 1),
                    difficulty = LEAST(10, GREATEST(1,
                        5 + (2.5 - COALESCE(ease, 2.5)) * (4 / 1.2) + 0.5 * COALESCE(lapses, 0)))
                  WHERE state IS NULL AND COALESCE(reps, 0) > 0""")


def downgrade() -> None:
    for col in ("step", "state", "difficulty", "stability"):
        op.execute(f"ALTER TABLE review_cards DROP COLUMN IF EXISTS {col}")
