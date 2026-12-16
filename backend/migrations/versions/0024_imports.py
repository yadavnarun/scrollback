"""bulk imports (docs/importing.md)

Schema:
- imports: one row per bulk import a user starts (a paste, a bookmarks file, an Instagram/Takeout/Pocket export, a
  YouTube playlist). A 'draft' keeps the parsed links in `entries` until the user picks what to queue.
- reels.import_id: the import that created the item (NULL for everything saved one at a time). Deleting an import
  record keeps its items.

Additive only; downgrade drops both (import records are bookkeeping: the items themselves stay).

Revision ID: 0024
"""
from alembic import op

revision = "0024"
down_revision = "0023"


def upgrade() -> None:
    op.execute("""CREATE TABLE IF NOT EXISTS imports (
        id SERIAL PRIMARY KEY,
        user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
        status VARCHAR(20) NOT NULL DEFAULT 'draft',
        source VARCHAR(40) NOT NULL DEFAULT 'text',
        filename TEXT,
        mode VARCHAR(10) NOT NULL DEFAULT 'full',
        vault_ids JSONB NOT NULL DEFAULT '[]'::jsonb,
        entries JSONB NOT NULL DEFAULT '[]'::jsonb,
        stats JSONB NOT NULL DEFAULT '{}'::jsonb,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        started_at TIMESTAMPTZ)""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_imports_user_id ON imports (user_id)")
    op.execute("ALTER TABLE reels ADD COLUMN IF NOT EXISTS import_id INTEGER REFERENCES imports(id) ON DELETE SET NULL")
    op.execute("CREATE INDEX IF NOT EXISTS ix_reels_import_id ON reels (import_id)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_reels_import_id")
    op.execute("ALTER TABLE reels DROP COLUMN IF EXISTS import_id")
    op.execute("DROP TABLE IF EXISTS imports")
