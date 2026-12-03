"""drop the old `jobs` table: the queue moved to Procrastinate in 0017

0017 copied every job still waiting or running in `jobs` into procrastinate_jobs and left the table in place, unused.
Nothing reads or writes it any more (app.models.Job maps the `job_queue` view over procrastinate_jobs), so it goes.
Its leftover rows were all finished, failed or migrated jobs.

Revision ID: 0018
"""
from alembic import op

revision = "0018"
down_revision = "0017"


def upgrade() -> None:
    op.execute("DROP TABLE IF EXISTS jobs")


def downgrade() -> None:
    # The table only held history. A downgrade below 0017 isn't supported (Procrastinate's schema stays), so nothing
    # needs it back.
    pass
