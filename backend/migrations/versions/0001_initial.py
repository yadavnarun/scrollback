"""initial schema

Revision ID: 0001
"""
from alembic import op

from app.models import Base

revision = "0001"
down_revision = None


def _tables():
    return [t for t in Base.metadata.sorted_tables if not t.info.get("is_view")]  # views are made by migrations


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    Base.metadata.create_all(op.get_bind(), tables=_tables())


def downgrade() -> None:
    Base.metadata.drop_all(op.get_bind(), tables=_tables())
