"""bring installs made by the old, model-driven 0001 to the same schema as a fresh install

0001 used to run `Base.metadata.create_all` with whatever app.models said at install time; it's now frozen to the v1
tables (see 0001). The later, idempotent migrations then skipped what create_all had already made, so those
installs differ from a fresh one in three details only (checked against app.models at every past commit):

- review_cards.ease / interval_days defaults were stored as '2.5'::double precision / '0'::double precision
  instead of 2.5 / 0 (same value, different spelling);
- profile.id had no DEFAULT 1 and no CHECK (id = 1) (0015 has both; create_all didn't know about them).

Each step is a no-op where the schema is already right, so this is safe on every install. The CHECK is only added
when no row breaks it (the app only ever writes id 1); otherwise a warning is logged and the table is left as is.

Revision ID: 0020
"""
from alembic import op

revision = "0020"
down_revision = "0019"


def upgrade() -> None:
    op.execute("ALTER TABLE review_cards ALTER COLUMN ease SET DEFAULT 2.5")
    op.execute("ALTER TABLE review_cards ALTER COLUMN interval_days SET DEFAULT 0")
    op.execute("ALTER TABLE profile ALTER COLUMN id SET DEFAULT 1")
    op.execute("""
        DO $$ BEGIN
          IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'profile'::regclass AND conname = 'profile_id_check')
          THEN
            IF EXISTS (SELECT 1 FROM profile WHERE id <> 1) THEN
              RAISE WARNING 'profile has rows with id <> 1: CHECK (id = 1) not added';
            ELSE
              ALTER TABLE profile ADD CONSTRAINT profile_id_check CHECK (id = 1);
            END IF;
          END IF;
        END $$""")


def downgrade() -> None:
    # Nothing to undo: these are the definitions 0003 and 0015 already give a fresh install.
    pass
