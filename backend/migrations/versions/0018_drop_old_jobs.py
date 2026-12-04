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
    # The table only held history, and a downgrade below 0017 isn't supported either.
    raise NotImplementedError("0018 is irreversible (the old `jobs` table and its history were dropped). Scrollback "
                              "migrations are forward-only; restore a backup instead (docs/upgrading.md).")
