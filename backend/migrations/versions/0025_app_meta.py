"""app_meta: install-wide facts the app records about itself; first, which search models it uses (app.search_models)

Schema:
- app_meta: key/value rows. `embed_model` and `rerank_model` are the embedding model and reranker this install uses,
  recorded on first start so that a later release changing the defaults doesn't swap the model under the vectors
  already stored in `chunks.embedding`.

Data: an install that already has items gets `search_models_legacy`, so its first start records the models it was
using (the old defaults, multilingual-e5-large and bge-reranker-v2-m3, unless EMBED_MODEL / RERANK_MODEL are set)
instead of the new, smaller defaults. A fresh install gets nothing and records the defaults.

Additive only; downgrade drops the table (the next start records the models again).

Revision ID: 0025
"""
from alembic import op

revision = "0025"
down_revision = "0024"


def upgrade() -> None:
    op.execute("""CREATE TABLE IF NOT EXISTS app_meta (
        key VARCHAR(64) PRIMARY KEY,
        value TEXT NOT NULL,
        updated_at TIMESTAMPTZ NOT NULL DEFAULT now())""")
    op.execute("INSERT INTO app_meta (key, value) SELECT 'search_models_legacy', 'yes' "
               "WHERE EXISTS (SELECT 1 FROM reels) ON CONFLICT (key) DO NOTHING")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS app_meta")
