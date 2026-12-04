"""switch embeddings to multilingual-e5-large (1024 dims); items are re-embedded by the worker

Revision ID: 0011
"""
from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.execute("""
        DO $$ BEGIN
          IF (SELECT atttypmod FROM pg_attribute WHERE attrelid = 'chunks'::regclass AND attname = 'embedding') <> 1024 THEN
            DROP INDEX IF EXISTS ix_chunks_embedding;
            ALTER TABLE chunks ALTER COLUMN embedding TYPE vector(1024) USING NULL;
          END IF;
        END $$""")
    op.execute("CREATE INDEX IF NOT EXISTS ix_chunks_embedding ON chunks USING hnsw (embedding vector_cosine_ops)")


def downgrade() -> None:
    raise NotImplementedError("0011 is irreversible: the 384-dim embeddings it replaced are gone. Scrollback "
                              "migrations are forward-only; restore a backup instead (docs/upgrading.md).")
