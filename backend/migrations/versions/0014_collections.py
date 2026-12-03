"""the owner's collections (DIY, Projects, Content ideas, Learn) and item membership

Revision ID: 0014
"""
from alembic import op

revision = "0014"
down_revision = "0013"

DEFAULTS = [
    ("DIY", "Things to build, fix, repair or make with your hands", 0),
    ("Projects", "Ideas for things to build: apps, tools, side projects, experiments", 1),
    ("Content ideas", "Formats, hooks, edits and ideas for making your own videos and posts", 2),
    ("Learn", "Concepts and knowledge worth studying properly", 3),
]


def upgrade() -> None:
    op.execute("""CREATE TABLE IF NOT EXISTS collections (
        id SERIAL PRIMARY KEY, name VARCHAR(60) NOT NULL UNIQUE, description TEXT,
        position INTEGER NOT NULL DEFAULT 0, created_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    op.execute("""CREATE TABLE IF NOT EXISTS reel_collections (
        reel_id INTEGER NOT NULL REFERENCES reels(id) ON DELETE CASCADE,
        collection_id INTEGER NOT NULL REFERENCES collections(id) ON DELETE CASCADE,
        source VARCHAR(10) NOT NULL DEFAULT 'user', created_at TIMESTAMPTZ NOT NULL DEFAULT now(),
        PRIMARY KEY (reel_id, collection_id))""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_reel_collections_collection ON reel_collections (collection_id)")
    for name, desc, pos in DEFAULTS:
        op.execute(f"""INSERT INTO collections (name, description, position)
                       SELECT '{name}', '{desc}', {pos}
                       WHERE NOT EXISTS (SELECT 1 FROM collections)
                          OR NOT EXISTS (SELECT 1 FROM collections WHERE name = '{name}')
                       ON CONFLICT (name) DO NOTHING""")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS reel_collections")
    op.execute("DROP TABLE IF EXISTS collections")
